"""SQLite storage. The schema enforces the invariants; Python only validates early.

Invariants (never false in any row):
  * a map result is between two different, existing teams
  * scores are non-negative, the map has a winner (no draws), dates are real ISO dates
  * (match_id, map_name) is unique, so re-importing a file cannot double-count
  * a roster change has at least one player in or out, from a known source
Map names are validated in the importer (not CHECK) because the map pool changes.
"""
import sqlite3
from pathlib import Path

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
    conn.commit()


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
    """Return the team_id for `name`, creating the team if needed."""
    conn.execute("INSERT OR IGNORE INTO teams(name) VALUES (?)", (name,))
    return conn.execute("SELECT team_id FROM teams WHERE name = ?", (name,)).fetchone()[0]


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
