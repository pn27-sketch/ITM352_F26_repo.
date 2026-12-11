"""Roster-change scraper for Liquipedia (web scraping requirement).

Polite-scraping rules implemented here:
  * Uses Liquipedia's MediaWiki API (not raw page scraping) with a descriptive
    User-Agent that includes a contact address (required by their API terms).
  * Only hosts in config.SCRAPE_ALLOWED_HOSTS can be requested.
  * At most one request per SCRAPE_MIN_INTERVAL_SECONDS; if called sooner the
    scraper refuses (it never blocks the web server) and tells the user to wait.
  * Every fetched page is cached in SQLite for SCRAPE_CACHE_TTL_HOURS.
  * Timeout, TLS verification, and a response-size cap on every request.
IMPORTANT: Re-read https://liquipedia.net/api-terms-of-use before using this, and
inspect a real page to confirm the table layout that parse_transfers() expects.
"""
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import pandas as pd
import requests
from bs4 import BeautifulSoup

import config
from cs2pm import importers
from cs2pm.errors import NotConfiguredError, ScraperError, ValidationError

logger = logging.getLogger(__name__)

PAGE_TITLE_RE = re.compile(r"^[A-Za-z0-9_\-\.\(\)' ]{1,80}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")
_last_request_at = None        # monotonic time of the last live request


def user_agent():
    if not config.SCRAPER_CONTACT:
        raise NotConfiguredError(
            "Set the CS2PM_SCRAPER_CONTACT environment variable to your email address "
            "before scraping. Liquipedia requires an identifying contact in the User-Agent.")
    return f"CS2ProManager/1.0 (ITM352 class project; contact: {config.SCRAPER_CONTACT})"


def _check_host(url):
    if urlparse(url).hostname not in config.SCRAPE_ALLOWED_HOSTS:
        raise ScraperError("Refusing to fetch a host that is not on the allowlist.")


def _cache_get(conn, url, now):
    row = conn.execute("SELECT fetched_at, body FROM scrape_cache WHERE url = ?", (url,)).fetchone()
    if row and now - datetime.fromisoformat(row["fetched_at"]) < timedelta(hours=config.SCRAPE_CACHE_TTL_HOURS):
        return row["body"]
    return None


def fetch_page_html(conn, page_title, session=None, now=None, clock=time.monotonic):
    """Return the rendered HTML of a Liquipedia page (from cache when fresh)."""
    global _last_request_at
    if not PAGE_TITLE_RE.match(page_title or ""):
        raise ValidationError("Page title may only use letters, numbers, spaces and _ - . ( ) ' "
                              "(for example: Team_Liquid).")
    agent = user_agent()                         # fail early if not configured
    now = now or datetime.now(timezone.utc)
    page = page_title.strip().replace(" ", "_")
    cache_key = f"{config.LIQUIPEDIA_API}?action=parse&page={page}"
    _check_host(cache_key)

    cached = _cache_get(conn, cache_key, now)
    if cached is not None:
        return cached

    if _last_request_at is not None and clock() - _last_request_at < config.SCRAPE_MIN_INTERVAL_SECONDS:
        wait = int(config.SCRAPE_MIN_INTERVAL_SECONDS - (clock() - _last_request_at)) + 1
        raise ScraperError(f"Rate limit: wait about {wait} seconds before the next live request.",
                           {"retry_after_seconds": wait})
    _last_request_at = clock()

    session = session or requests.Session()
    try:
        resp = session.get(config.LIQUIPEDIA_API,
                           params={"action": "parse", "page": page, "prop": "text", "format": "json"},
                           headers={"User-Agent": agent, "Accept-Encoding": "gzip"},
                           timeout=config.SCRAPE_TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        logger.warning("Liquipedia request failed: %s", exc)
        raise ScraperError("Could not reach Liquipedia. Check your connection and try again.") from exc
    if resp.status_code == 429:
        raise ScraperError("Liquipedia says we are going too fast (HTTP 429). Wait a few minutes.")
    if resp.status_code != 200:
        raise ScraperError(f"Liquipedia answered with HTTP {resp.status_code}.")
    if len(resp.content) > config.SCRAPE_MAX_BYTES:
        raise ScraperError("The response was larger than expected, so it was discarded.")
    try:
        html = resp.json()["parse"]["text"]["*"]
    except (ValueError, KeyError, TypeError) as exc:
        raise ScraperError("Liquipedia returned something unexpected (the page may not exist).") from exc

    with conn:
        conn.execute("INSERT OR REPLACE INTO scrape_cache(url, fetched_at, body) VALUES (?,?,?)",
                     (cache_key, now.isoformat(), html))
    return html


def parse_transfers(html, team):
    """Extract roster changes for `team` from a transfers table.

    Expected row layout (4 cells): Date | Player | Old team | New team.
    If the live page differs, this is the only function that needs adjusting.
    """
    soup = BeautifulSoup(html, "html.parser")
    me, rows = team.strip().lower(), []
    for tr in soup.select("table tr"):
        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if len(cells) < 4 or not DATE_RE.match(cells[0]):
            continue
        day, player, old_team, new_team = cells[0][:10], cells[1], cells[2], cells[3]
        if new_team.lower() == me:
            rows.append({"team": team, "changed_on": day, "player_in": player, "player_out": ""})
        elif old_team.lower() == me:
            rows.append({"team": team, "changed_on": day, "player_in": "", "player_out": player})
    return rows


def scrape_team(conn, team, page_title, session=None):
    """Fetch, parse and store roster changes. Returns an importers.ImportResult."""
    html = fetch_page_html(conn, page_title, session=session)
    rows = parse_transfers(html, team)
    if not rows:
        raise ScraperError("The page loaded, but no roster changes for that team were found. "
                           "Check the team name matches the page, or update parse_transfers().")
    data = pd.DataFrame(rows).to_csv(index=False).encode("utf-8")
    return importers.import_roster_csv(conn, data, source="scrape")
