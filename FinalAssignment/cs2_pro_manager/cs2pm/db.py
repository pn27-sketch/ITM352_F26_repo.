"""SQLite storage. The schema enforces the invariants; Python only validates early.

Invariants (never false in any row):
  * a map result is between two different, existing teams
  * scores are non-negative, the map has a winner (no draws), dates are real ISO dates
  * (match_id, map_name) is unique, so re-importing a file cannot double-count
  * a roster change has at least one player in or out, from a known source
Map names are validated in the importer (not CHECK) because the map pool changes.
"""
import logging
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from cs2pm.errors import ValidationError

logger = logging.getLogger(__name__)

ROSTER_DDL = """
CREATE TABLE IF NOT EXISTS roster_changes (
    id         INTEGER PRIMARY KEY,
    team_id    INTEGER NOT NULL REFERENCES teams(team_id) ON DELETE RESTRICT,
    changed_on TEXT    NOT NULL CHECK (date(changed_on) = changed_on),
    player_in  TEXT    NOT NULL DEFAULT '',
    player_out TEXT    NOT NULL DEFAULT '',
    source     TEXT    NOT NULL CHECK (source IN ('csv', 'scrape', 'api')),
    CHECK (player_in <> '' OR player_out <> ''),
    UNIQUE (team_id, changed_on, player_in, player_out)
);
CREATE INDEX IF NOT EXISTS idx_roster_team ON roster_changes(team_id, changed_on);
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams (
    team_id INTEGER PRIMARY KEY,
    name    TEXT NOT NULL UNIQUE CHECK (length(name) BETWEEN 1 AND 80)
);

CREATE TABLE IF NOT EXISTS map_results (
    id        INTEGER PRIMARY KEY,
    match_id  TEXT    NOT NULL CHECK (length(match_id) BETWEEN 1 AND 40),
    played_on TEXT    NOT NULL CHECK (date(played_on) = played_on),
    map_name  TEXT    NOT NULL,
    team_a_id INTEGER NOT NULL REFERENCES teams(team_id) ON DELETE RESTRICT,
    team_b_id INTEGER NOT NULL REFERENCES teams(team_id) ON DELETE RESTRICT,
    score_a   INTEGER NOT NULL CHECK (score_a >= 0),
    score_b   INTEGER NOT NULL CHECK (score_b >= 0),
    event     TEXT    NOT NULL DEFAULT '',
    CHECK (team_a_id <> team_b_id),
    CHECK (score_a <> score_b),
    UNIQUE (match_id, map_name)
);
CREATE INDEX IF NOT EXISTS idx_maps_date ON map_results(played_on);
CREATE INDEX IF NOT EXISTS idx_maps_a    ON map_results(team_a_id, played_on);
CREATE INDEX IF NOT EXISTS idx_maps_b    ON map_results(team_b_id, played_on);

{ROSTER_DDL}

CREATE TABLE IF NOT EXISTS scrape_cache (
    url        TEXT PRIMARY KEY,
    fetched_at TEXT NOT NULL,
    body       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    user_id       INTEGER PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE CHECK (length(username) BETWEEN 3 AND 32),
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('admin', 'viewer')),
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash   TEXT PRIMARY KEY,
    user_id      INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    created_at   TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    ip           TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

CREATE TABLE IF NOT EXISTS login_failures (
    id        INTEGER PRIMARY KEY,
    username  TEXT NOT NULL,
    ip        TEXT NOT NULL,
    failed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_login_failures ON login_failures(username, ip, failed_at);
""".replace("{ROSTER_DDL}", ROSTER_DDL)


def connect(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn):
    conn.executescript(SCHEMA)
    _allow_api_source(conn)
    _enforce_unique_team_names(conn)
    conn.commit()


def _enforce_unique_team_names(conn):
    """'MOUZ' and 'Mouz' must be one team. An index (not a column change) also protects old databases.

    If an old database already holds case-variant duplicates the index cannot be built; the app still
    starts, and `python manage.py list-duplicate-teams` / `merge-teams` fixes them.
    """
    try:
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_teams_name_nocase ON teams(name COLLATE NOCASE)")
    except sqlite3.IntegrityError:
        logger.warning("Duplicate team names that differ only by case exist; run: python manage.py list-duplicate-teams")


def _allow_api_source(conn):
    """Migration: databases made before the API importer only allowed csv/scrape.

    SQLite cannot alter a CHECK constraint, so the (small) table is rebuilt inside one
    transaction. It is a no-op on new databases and on ones already migrated.
    """
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='roster_changes'").fetchone()[0]
    if "'api'" in sql:
        return
    with conn:
        conn.execute("DROP INDEX IF EXISTS idx_roster_team")
        conn.execute("ALTER TABLE roster_changes RENAME TO roster_changes_old")
        conn.executescript(ROSTER_DDL)
        conn.execute("INSERT INTO roster_changes(id, team_id, changed_on, player_in, player_out, source)"
                     " SELECT id, team_id, changed_on, player_in, player_out, source FROM roster_changes_old")
        conn.execute("DROP TABLE roster_changes_old")


def get_or_create_team(conn, name):
    """Return the team_id for `name`, ignoring case, creating the team (with this spelling) if needed."""
    row = conn.execute("SELECT team_id FROM teams WHERE name = ? COLLATE NOCASE ORDER BY team_id LIMIT 1",
                       (name,)).fetchone()
    if row:
        return row[0]
    return conn.execute("INSERT INTO teams(name) VALUES (?)", (name,)).lastrowid


def find_team(conn, name):
    """Return (team_id, stored_name) for a name typed in any case, or None."""
    row = conn.execute("SELECT team_id, name FROM teams WHERE name = ? COLLATE NOCASE ORDER BY team_id LIMIT 1",
                       (name,)).fetchone()
    return None if row is None else (row[0], row[1])


def _resolve_exact_first(conn, name):
    """Prefer the exact spelling, so 'MOUZ' and 'Mouz' can be told apart when both exist."""
    row = conn.execute("SELECT team_id, name FROM teams WHERE name = ?", (name,)).fetchone()
    return (row[0], row[1]) if row else find_team(conn, name)


def find_name_duplicates(conn):
    """Groups of team names that differ only by case, for example [['MOUZ', 'Mouz']]."""
    rows = conn.execute("SELECT group_concat(name, '|') FROM teams GROUP BY lower(name) HAVING COUNT(*) > 1")
    return [r[0].split("|") for r in rows]


def merge_teams(conn, keep, drop):
    """Fold team `drop` into team `keep`: its maps and roster changes move over, then it is deleted."""
    kept, dropped = _resolve_exact_first(conn, keep), _resolve_exact_first(conn, drop)
    if kept is None or dropped is None:
        raise ValidationError("Both team names must already exist.")
    if kept[0] == dropped[0]:
        raise ValidationError("Those names are the same team already.")
    k, d = kept[0], dropped[0]
    with conn:
        # Maps between the two would become a team playing itself, which is a data error, so they go.
        conn.execute("DELETE FROM map_results WHERE (team_a_id = ? AND team_b_id = ?) OR (team_a_id = ? AND team_b_id = ?)",
                     (k, d, d, k))
        conn.execute("UPDATE map_results SET team_a_id = ? WHERE team_a_id = ?", (k, d))
        conn.execute("UPDATE map_results SET team_b_id = ? WHERE team_b_id = ?", (k, d))
        conn.execute("UPDATE OR IGNORE roster_changes SET team_id = ? WHERE team_id = ?", (k, d))
        conn.execute("DELETE FROM roster_changes WHERE team_id = ?", (d,))     # exact duplicates that were ignored
        conn.execute("DELETE FROM teams WHERE team_id = ?", (d,))
    return kept[1], dropped[1]


def backup_database(src_path, dest_dir, now=None):
    """Write a consistent copy of the database (SQLite's online backup) and return its path."""
    now = now or datetime.now(timezone.utc)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"cs2pm-{now.strftime('%Y%m%d-%H%M%S')}.db"
    source, target = sqlite3.connect(str(src_path)), sqlite3.connect(str(dest))
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    os.chmod(dest, 0o600)               # the copy holds password hashes, so keep it private
    return dest


def team_names(conn):
    return [r["name"] for r in conn.execute("SELECT name FROM teams ORDER BY name")]


def counts(conn):
    q = lambda sql: conn.execute(sql).fetchone()[0]
    return {
        "teams": q("SELECT COUNT(*) FROM teams"),
        "maps": q("SELECT COUNT(*) FROM map_results"),
        "roster_changes": q("SELECT COUNT(*) FROM roster_changes"),
        "first_date": conn.execute("SELECT MIN(played_on) FROM map_results").fetchone()[0],
        "last_date": conn.execute("SELECT MAX(played_on) FROM map_results").fetchone()[0],
    }


def clear_all(conn):
    """Delete every imported row (children first because of RESTRICT keys)."""
    with conn:
        conn.execute("DELETE FROM map_results")
        conn.execute("DELETE FROM roster_changes")
        conn.execute("DELETE FROM teams")
