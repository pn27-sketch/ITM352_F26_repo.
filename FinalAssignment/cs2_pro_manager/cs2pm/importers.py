"""CSV import and export (File I/O).

Validation happens here, at the boundary. Bad rows are rejected with a line
number and a reason; good rows are still imported, and the user sees both counts.
Re-importing the same file is safe because duplicates are ignored by UNIQUE keys.
"""
import io
import re
from dataclasses import dataclass, field
from datetime import datetime

import pandas as pd

import config
from cs2pm import db
from cs2pm.errors import ValidationError

MAP_COLUMNS = ["match_id", "played_on", "map_name", "team_a", "team_b", "score_a", "score_b"]
ROSTER_COLUMNS = ["team", "changed_on", "player_in", "player_out"]
MAX_ERRORS_SHOWN = 25
MAX_TEAM_NAME = 80                 # matches the CHECK on teams.name in the schema


@dataclass
class ImportResult:
    kind: str
    rows_read: int = 0
    inserted: int = 0
    duplicates: int = 0
    errors: list = field(default_factory=list)

    @property
    def rejected(self):
        return len(self.errors)


def _clean(text):
    return re.sub(r"\s+", " ", str(text)).strip()


def _read_csv(data, required):
    """Parse bytes into a DataFrame of strings and check the header."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationError("The file is not UTF-8 text. Re-save it as CSV (UTF-8).") from exc
    try:
        df = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)
    except (pd.errors.EmptyDataError, pd.errors.ParserError) as exc:
        raise ValidationError("The file could not be read as a CSV with a header row.") from exc
    df.columns = [c.strip().lower() for c in df.columns]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValidationError(
            "Missing required column(s): " + ", ".join(missing),
            {"required": required, "found": list(df.columns)},
        )
    if len(df) > config.MAX_IMPORT_ROWS:
        raise ValidationError(f"Too many rows ({len(df)}). The limit is {config.MAX_IMPORT_ROWS}.")
    return df


def _parse_date(value):
    try:
        return datetime.strptime(_clean(value), "%Y-%m-%d").date().isoformat()
    except ValueError as exc:
        raise ValueError(f"date '{value}' must look like 2026-03-14") from exc


def _canonical_map(value):
    lookup = {m.lower(): m for m in config.MAP_POOL}
    name = _clean(value).lower()
    if name not in lookup:
        raise ValueError(f"unknown map '{value}' (expected one of {', '.join(config.MAP_POOL)})")
    return lookup[name]


def validate_map_row(row):
    """Return a clean tuple for one CSV row or raise ValueError with the reason."""
    match_id = _clean(row["match_id"])
    team_a, team_b = _clean(row["team_a"]), _clean(row["team_b"])
    if not match_id or not team_a or not team_b:
        raise ValueError("match_id, team_a and team_b cannot be empty")
    if team_a.lower() == team_b.lower():
        raise ValueError("team_a and team_b must be different teams")
    if max(len(team_a), len(team_b)) > MAX_TEAM_NAME:
        raise ValueError(f"team names can be at most {MAX_TEAM_NAME} characters")
    try:
        score_a, score_b = int(row["score_a"]), int(row["score_b"])
    except ValueError as exc:
        raise ValueError("scores must be whole numbers") from exc
    if min(score_a, score_b) < 0 or max(score_a, score_b) > 60:
        raise ValueError("scores must be between 0 and 60")
    if score_a == score_b:
        raise ValueError("a finished map cannot end in a draw")
    if max(score_a, score_b) < 13:
        raise ValueError("the winning team needs at least 13 rounds")
    event = _clean(row.get("event", ""))
    return (match_id, _parse_date(row["played_on"]), _canonical_map(row["map_name"]),
            team_a, team_b, score_a, score_b, event)


def import_maps_csv(conn, data):
    df = _read_csv(data, MAP_COLUMNS)
    result = ImportResult("map results", rows_read=len(df))
    good = []
    for i, row in enumerate(df.to_dict("records"), start=2):   # line 1 is the header
        try:
            good.append(validate_map_row(row))
        except ValueError as exc:
            result.errors.append(f"line {i}: {exc}")
    with conn:
        for (match_id, day, map_name, a, b, sa, sb, event) in good:
            ida, idb = db.get_or_create_team(conn, a), db.get_or_create_team(conn, b)
            cur = conn.execute(
                "INSERT OR IGNORE INTO map_results"
                "(match_id, played_on, map_name, team_a_id, team_b_id, score_a, score_b, event)"
                " VALUES (?,?,?,?,?,?,?,?)", (match_id, day, map_name, ida, idb, sa, sb, event))
            result.inserted += cur.rowcount
            result.duplicates += 1 - cur.rowcount
    result.errors = result.errors[:MAX_ERRORS_SHOWN]
    return result


def import_roster_csv(conn, data, source="csv"):
    df = _read_csv(data, ROSTER_COLUMNS)
    result = ImportResult("roster changes", rows_read=len(df))
    good = []
    for i, row in enumerate(df.to_dict("records"), start=2):
        try:
            team, p_in, p_out = _clean(row["team"]), _clean(row["player_in"]), _clean(row["player_out"])
            if not team:
                raise ValueError("team cannot be empty")
            if len(team) > MAX_TEAM_NAME:
                raise ValueError(f"team names can be at most {MAX_TEAM_NAME} characters")
            if not p_in and not p_out:
                raise ValueError("give a player_in, a player_out, or both")
            good.append((team, _parse_date(row["changed_on"]), p_in, p_out))
        except ValueError as exc:
            result.errors.append(f"line {i}: {exc}")
    with conn:
        for team, day, p_in, p_out in good:
            cur = conn.execute(
                "INSERT OR IGNORE INTO roster_changes(team_id, changed_on, player_in, player_out, source)"
                " VALUES (?,?,?,?,?)", (db.get_or_create_team(conn, team), day, p_in, p_out, source))
            result.inserted += cur.rowcount
            result.duplicates += 1 - cur.rowcount
    result.errors = result.errors[:MAX_ERRORS_SHOWN]
    return result


def _safe_cell(value):
    """Stop spreadsheet formula injection when a CSV is opened in Excel."""
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def export_maps_csv(conn):
    df = pd.read_sql_query(
        "SELECT m.match_id, m.played_on, m.map_name, ta.name AS team_a, tb.name AS team_b,"
        " m.score_a, m.score_b, m.event FROM map_results m"
        " JOIN teams ta ON ta.team_id = m.team_a_id JOIN teams tb ON tb.team_id = m.team_b_id"
        " ORDER BY m.played_on, m.match_id, m.map_name", conn)
    for col in ("match_id", "team_a", "team_b", "event"):
        df[col] = df[col].map(_safe_cell)
    return df.to_csv(index=False)


def export_roster_csv(conn):
    df = pd.read_sql_query(
        "SELECT t.name AS team, r.changed_on, r.player_in, r.player_out FROM roster_changes r"
        " JOIN teams t ON t.team_id = r.team_id ORDER BY r.changed_on, t.name", conn)
    for col in ("team", "player_in", "player_out"):
        df[col] = df[col].map(_safe_cell)
    return df.to_csv(index=False)


def convert_map_csv(df, columns, date_format=None):
    """Reshape another dataset (one row per map) into this app's map-result CSV format.

    `columns` maps our names to the source's column names, for example
    {"played_on": "date", "map_name": "map", "team_a": "team1", "team_b": "team2",
     "score_a": "score1", "score_b": "score2"}; "match_id" and "event" are optional.
    Returns (converted DataFrame, number of rows dropped for an unreadable date or missing value).
    """
    required = ["played_on", "map_name", "team_a", "team_b", "score_a", "score_b"]
    missing = [name for name in required if not columns.get(name)]
    if missing:
        raise ValidationError("Say which source column holds: " + ", ".join(missing))
    absent = [src for src in columns.values() if src and src not in df.columns]
    if absent:
        raise ValidationError("These columns are not in the file: " + ", ".join(absent),
                              {"available": list(df.columns)})
    out = pd.DataFrame({name: df[src] for name, src in columns.items() if src})
    dates = pd.to_datetime(out["played_on"], format=date_format, errors="coerce")
    keep = dates.notna() & out[required].replace("", pd.NA).notna().all(axis=1)
    out = out[keep].copy()
    out["played_on"] = dates[keep].dt.strftime("%Y-%m-%d")
    if "match_id" not in out.columns:      # (match, map) must be unique, so build a match id from what identifies a match
        out["match_id"] = (out["played_on"] + "-" + out["team_a"].str.strip() + "-" + out["team_b"].str.strip()).str.slice(0, 40)
    if "event" not in out.columns:
        out["event"] = ""
    return out[MAP_COLUMNS + ["event"]], int((~keep).sum())
