"""Importer for the Cito CS2 API (https://citoapi.com/docs/api/cs2/).

What it does: pulls finished matches (with per-map scores) and roster changes for a
short watchlist of teams, converts them to this app's CSV import format, and runs
them through the normal validated import path.

Quota safety (the free plan is 500 requests a month, and old data is cut off):
  * Each sync has a hard request budget (default 25). When it is reached the sync
    stops cleanly and imports what it already has.
  * Only teams you name are fetched, never "the whole league".
  * Per-match map details are fetched only if the match list itself lacks maps.
  * The local SQLite database keeps everything, so history accumulates across syncs.

The API key is read from the CITO_API_KEY environment variable. It is sent only in
the x-api-key header over HTTPS, and never logged, stored, or put in an error message.
"""
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests

import config
from cs2pm import importers
from cs2pm.errors import (BudgetReachedError, ExternalApiError, NotConfiguredError,
                          ValidationError)

logger = logging.getLogger(__name__)

TEAM_INPUT_RE = re.compile(r"^[A-Za-z0-9 _\-\.']{1,60}$")
ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,80}$")
MAX_TEAMS = 8
MAX_PAGES_PER_TEAM = 2          # 200 rows per page, so up to 400 matches per team per sync

HINTS = {
    401: "The API key was rejected. Check the CITO_API_KEY environment variable.",
    403: "Your Cito plan does not include this data.",
    429: "A rate or quota limit was reached (on the free plan, data older than your plan's "
         "window is refused). Wait a minute, shorten the date range, or check your usage.",
}


class CitoClient:
    """Thin, budgeted wrapper around requests for Cito's GET endpoints."""

    def __init__(self, api_key=None, session=None, max_requests=config.API_DEFAULT_MAX_REQUESTS,
                 base_url=config.CITO_BASE_URL):
        self._key = api_key or os.environ.get("CITO_API_KEY")
        if not self._key:
            raise NotConfiguredError(
                "Set the CITO_API_KEY environment variable to your Cito API key and restart the app. "
                "Keep the key out of code, chat messages and screenshots.")
        self.session = session or requests.Session()
        self.max_requests, self.base_url = max_requests, base_url.rstrip("/")
        self.requests_made, self.credits_remaining = 0, None

    def __repr__(self):                       # never show the key in logs or tracebacks
        return f"<CitoClient requests={self.requests_made}/{self.max_requests}>"

    def get(self, path, params=None):
        """GET one endpoint and return the decoded {success, data, meta} envelope."""
        if self.requests_made >= self.max_requests:
            raise BudgetReachedError(f"Request budget of {self.max_requests} reached for this sync.")
        self.requests_made += 1
        try:
            resp = self.session.get(self.base_url + path, params=params, timeout=config.API_TIMEOUT_SECONDS,
                                    headers={"x-api-key": self._key, "Accept": "application/json",
                                             "User-Agent": "CS2ProManager/1.0 (ITM352 class project)"})
        except requests.RequestException as exc:
            logger.warning("Cito request failed: %s", type(exc).__name__)
            raise ExternalApiError("Could not reach the Cito API. Check your connection and try again.") from exc
        self._note_credits(resp)
        if resp.status_code != 200:
            raise self._error_for(resp)
        if len(resp.content) > config.API_MAX_BYTES:
            raise ExternalApiError("The API response was larger than expected, so it was discarded.")
        try:
            body = resp.json()
        except ValueError as exc:
            raise ExternalApiError("The Cito API returned something that is not JSON.") from exc
        if not isinstance(body, dict) or body.get("success") is False:
            raise ExternalApiError("The Cito API reported a failure for that request.")
        return body

    def pages(self, path, params, rows_of, max_pages):
        """Yield rows from a paginated endpoint, stopping at the last page or `max_pages`."""
        page = 1
        while True:
            body = self.get(path, {**params, "page": page, "limit": 200})
            yield from rows_of(body)
            if not (body.get("meta") or {}).get("hasNext") or page >= max_pages:
                return
            page += 1

    def _note_credits(self, resp):
        raw = getattr(resp, "headers", {}).get("X-Cito-Credits-Remaining")
        if raw is not None and str(raw).isdigit():
            self.credits_remaining = int(raw)

    @staticmethod
    def _error_for(resp):
        code = message = ""
        try:
            err = resp.json().get("error")
            if isinstance(err, dict):
                code, message = str(err.get("code", "")), str(err.get("message", ""))
            elif isinstance(err, str):
                message = err
        except (ValueError, AttributeError):
            pass
        detail = f", {code}" if code else ""
        hint = HINTS.get(resp.status_code, "")
        extra = f" {message}" if message and not hint else ""
        return ExternalApiError(f"The Cito API refused the request (HTTP {resp.status_code}{detail}). {hint}{extra}".strip(),
                                {"status": resp.status_code, "code": code})


# ---------------------------------------------------------------- pure mappers (unit-tested)
def _score(game, side):
    """Read a map score whether the API gives team1Score or a nested score object."""
    value = game.get(f"team{side}Score")
    if value is None and isinstance(game.get("score"), dict):
        value = game["score"].get(f"team{side}")
    return value


def match_to_rows(match, maps):
    """Convert one finished match and its maps into map-result rows. Skips unplayed and forfeited maps."""
    rows, skipped = [], 0
    day = str(match.get("startsAt") or "")[:10]
    for game in maps or []:
        played = (game.get("status") == "completed" and game.get("resultType") in (None, "played")
                  and not game.get("isForfeit"))
        s1, s2 = _score(game, 1), _score(game, 2)
        if not played or not isinstance(s1, int) or not isinstance(s2, int):
            skipped += 1
            continue
        rows.append({"match_id": match.get("id", ""), "played_on": day, "map_name": game.get("mapName", ""),
                     "team_a": match.get("team1Name", ""), "team_b": match.get("team2Name", ""),
                     "score_a": s1, "score_b": s2, "event": match.get("eventName") or ""})
    return rows, skipped


def transfers_to_rows(transfers):
    """Convert transfer records to roster-change rows (one for each real team involved)."""
    rows = []
    for t in transfers:
        player = (t.get("playerName") or "").strip()
        day = str(t.get("transferDate") or t.get("joinDate") or t.get("leaveDate") or "")[:10]
        if not player or not day:
            continue
        if t.get("toTeamName") and not t.get("toTeamIsNoTeam"):
            rows.append({"team": t["toTeamName"], "changed_on": day, "player_in": player, "player_out": ""})
        if t.get("fromTeamName") and not t.get("fromTeamIsNoTeam"):
            rows.append({"team": t["fromTeamName"], "changed_on": day, "player_in": "", "player_out": player})
    return rows


def roster_changes_to_rows(changes):
    """Convert /roster-changes/recent records (join/leave events) to roster-change rows."""
    rows = []
    for c in changes:
        player, team = (c.get("playerName") or "").strip(), c.get("teamName")
        day, kind = str(c.get("effectiveAt") or "")[:10], str(c.get("changeType") or "").lower()
        if not (player and team and day):
            continue
        if kind == "join":
            rows.append({"team": team, "changed_on": day, "player_in": player, "player_out": ""})
        elif kind in ("leave", "left"):
            rows.append({"team": team, "changed_on": day, "player_in": "", "player_out": player})
    return rows


# ---------------------------------------------------------------- orchestration
@dataclass
class SyncReport:
    results: list = field(default_factory=list)      # importers.ImportResult objects
    notes: list = field(default_factory=list)        # plain-language messages for the user
    requests_used: int = 0
    credits_remaining: int = None


def parse_team_list(raw):
    """Split 'a, b' into validated team names or slugs."""
    teams = [t.strip() for t in re.split(r"[,\n]", raw or "") if t.strip()]
    if not teams:
        raise ValidationError("Enter at least one team name or slug.")
    if len(teams) > MAX_TEAMS:
        raise ValidationError(f"Name at most {MAX_TEAMS} teams per sync to protect your monthly quota.")
    for t in teams:
        if not TEAM_INPUT_RE.match(t):
            raise ValidationError(f"'{t}' is not a valid team name. Use letters, numbers, spaces and - _ . ' only.")
    return teams


def sync_matches(client, teams, start, end, report):
    """Fetch finished matches for each team and return map-result rows."""
    matches = {}
    try:
        for team in teams:
            for m in client.pages("/cs2/matches/past", {"team": team, "from": start, "to": end},
                                  lambda b: b.get("data") or [], MAX_PAGES_PER_TEAM):
                if m.get("id") and m.get("status") == "completed":
                    matches.setdefault(m["id"], m)
    except BudgetReachedError:
        report.notes.append("The request budget ran out while listing matches, so some teams or pages are missing. "
                            "Raise the budget or sync fewer teams.")
    rows, skipped_maps, no_budget, details = [], 0, 0, 0
    for m in matches.values():
        maps = m.get("maps")
        if not isinstance(maps, list):
            if not ID_RE.match(str(m["id"])):
                continue
            try:
                maps = client.get(f"/cs2/matches/{m['id']}/maps").get("data") or []
                details += 1
            except BudgetReachedError:
                no_budget += 1
                continue
        got, skipped = match_to_rows(m, maps)
        rows.extend(got)
        skipped_maps += skipped
    report.notes.append(f"Found {len(matches)} finished matches and {len(rows)} played maps"
                        + (f"; {skipped_maps} unplayed or forfeited maps were skipped." if skipped_maps else "."))
    if details:
        report.notes.append(f"The match list had no map scores, so map details were fetched for {details} matches.")
    if no_budget:
        report.notes.append(f"The request budget ran out before map details could be fetched for {no_budget} matches. "
                            "Raise the budget or sync fewer teams.")
    return rows


def sync_roster(client, teams, start, report):
    rows = []
    try:
        for team in teams:
            rows.extend(transfers_to_rows(
                client.pages("/cs2/transfers", {"team": team, "after": f"{start}T00:00:00Z"},
                             lambda b: (b.get("data") or {}).get("transfers") or [], 1)))
    except BudgetReachedError:
        report.notes.append("The request budget ran out before roster changes were fetched for every team.")
    return rows


def sync(conn, client, teams, days, include_roster=True):
    """Pull matches (and roster changes) for `teams` over the last `days` days into the database."""
    now = datetime.now(timezone.utc)
    start, end = (now - timedelta(days=days)).date().isoformat(), now.date().isoformat()
    report = SyncReport()
    try:
        map_rows = sync_matches(client, teams, start, end, report)
        roster_rows = sync_roster(client, teams, start, report) if include_roster else []
    except ExternalApiError as exc:       # a real API failure: report how many requests it cost
        raise ExternalApiError(exc.message + f" ({client.requests_made} requests were used before this.)",
                               exc.details) from exc
    if map_rows:
        report.results.append(importers.import_maps_csv(conn, pd.DataFrame(map_rows).to_csv(index=False).encode()))
    if roster_rows:
        report.results.append(importers.import_roster_csv(conn, pd.DataFrame(roster_rows).to_csv(index=False).encode(),
                                                          source="api"))
    unknown = sorted({e.split("'")[1] for r in report.results for e in r.errors if "unknown map" in e and "'" in e})
    if unknown:
        report.notes.append("These map names are not in your map pool, so those rows were rejected: "
                            + ", ".join(unknown) + ". Add them with the CS2PM_MAP_POOL environment variable.")
    report.requests_used, report.credits_remaining = client.requests_made, client.credits_remaining
    return report
