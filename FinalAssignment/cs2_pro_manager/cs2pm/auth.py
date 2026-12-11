"""Authentication (who are you?) and session handling. Authorization lives in app.py.

Design decisions:
  * Accounts are created from the command line (manage.py), never from the web, so
    nobody who can reach the site can make themselves an account. Deny by default.
  * Passwords are stored only as salted hashes (Werkzeug scrypt). Plain passwords are
    never stored, logged, or returned.
  * Sessions are server-side rows. The browser holds a random token; the database
    stores only its SHA-256 hash. Logout deletes the row, so a stolen cookie dies too.
    Sessions expire after 2 idle hours or 12 hours in total.
  * 5 failed logins for the same username and IP lock that pair out for 15 minutes.
  * 'No such user' and 'wrong password' look identical (same message, same timing work).
  * Every decision is logged with the username, IP and outcome, never the password.
"""
import hashlib
import logging
import math
import os
import re
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from werkzeug.security import check_password_hash, generate_password_hash

from cs2pm.errors import AuthenticationError, LockedOutError, ValidationError

logger = logging.getLogger("cs2pm.auth")

ROLES = ("admin", "viewer")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
MIN_PASSWORD, MAX_PASSWORD = 10, 128
MAX_FAILURES, LOCKOUT_MINUTES = 5, 15
IDLE_MINUTES, ABSOLUTE_HOURS = 120, 12
COMMON_PASSWORDS = {"password123", "1234567890", "qwertyuiop", "letmein123", "iloveyou123", "admin12345"}
GENERIC_FAILURE = "Incorrect username or password."
HASH_METHOD = "scrypt"      # deliberately slow; the tests switch to a fast method

# Hashed once at import so unknown usernames cost the same time as wrong passwords.
_DUMMY_HASH = generate_password_hash("not-a-real-password-for-timing-only")


def _now():
    return datetime.now(timezone.utc)


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------------------------------------------------------- accounts
def validate_username(username):
    if not USERNAME_RE.match(username or ""):
        raise ValidationError("A username needs 3 to 32 letters, numbers, dots, dashes or underscores.")
    return username.lower()


def validate_password(password, username=""):
    if len(password) < MIN_PASSWORD:
        raise ValidationError(f"The password must be at least {MIN_PASSWORD} characters.")
    if len(password) > MAX_PASSWORD:
        raise ValidationError(f"The password must be at most {MAX_PASSWORD} characters.")
    lowered = password.lower()
    if lowered in COMMON_PASSWORDS or len(set(password)) < 4:
        raise ValidationError("That password is too easy to guess. Use a longer, less predictable one.")
    if username and username.lower() in lowered:
        raise ValidationError("The password must not contain the username.")


def create_user(conn, username, password, role="viewer"):
    name = validate_username(username)
    if role not in ROLES:
        raise ValidationError(f"The role must be one of: {', '.join(ROLES)}.")
    validate_password(password, name)
    try:
        with conn:
            cur = conn.execute("INSERT INTO users(username, password_hash, role, created_at) VALUES (?,?,?,?)",
                               (name, generate_password_hash(password, method=HASH_METHOD), role, _now().isoformat()))
    except sqlite3.IntegrityError as exc:
        raise ValidationError("That username is already taken.") from exc
    logger.info("user created username=%s role=%s", name, role)
    return cur.lastrowid


def set_password(conn, username, password):
    name = validate_username(username)
    validate_password(password, name)
    with conn:
        cur = conn.execute("UPDATE users SET password_hash = ? WHERE username = ?",
                           (generate_password_hash(password, method=HASH_METHOD), name))
        if cur.rowcount == 0:
            raise ValidationError("No such user.")
        conn.execute("DELETE FROM sessions WHERE user_id = (SELECT user_id FROM users WHERE username = ?)", (name,))
    logger.info("password changed username=%s (all sessions ended)", name)


def delete_user(conn, username):
    name = validate_username(username)
    row = conn.execute("SELECT role FROM users WHERE username = ?", (name,)).fetchone()
    if row is None:
        raise ValidationError("No such user.")
    admins = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'").fetchone()[0]
    if row["role"] == "admin" and admins <= 1:
        raise ValidationError("You cannot delete the last admin, or nobody could manage the site.")
    with conn:
        conn.execute("DELETE FROM users WHERE username = ?", (name,))     # sessions go with it (ON DELETE CASCADE)
    logger.info("user deleted username=%s", name)


def list_users(conn):
    return [dict(r) for r in conn.execute("SELECT username, role, created_at FROM users ORDER BY username")]


def user_count(conn):
    return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]


# ---------------------------------------------------------------- login
def authenticate(conn, username, password, ip="", now=None):
    """Return the user dict for valid credentials, or raise. Records failures and enforces lockout."""
    now = now or _now()
    key = (username or "").strip().lower()[:64]
    ip = (ip or "")[:64]
    with conn:
        conn.execute("DELETE FROM login_failures WHERE failed_at < ?", ((now - timedelta(days=1)).isoformat(),))
    window = (now - timedelta(minutes=LOCKOUT_MINUTES)).isoformat()
    count, latest = conn.execute("SELECT COUNT(*), MAX(failed_at) FROM login_failures"
                                 " WHERE username = ? AND ip = ? AND failed_at >= ?", (key, ip, window)).fetchone()
    if count >= MAX_FAILURES:
        remaining = datetime.fromisoformat(latest) + timedelta(minutes=LOCKOUT_MINUTES) - now
        minutes = max(1, math.ceil(remaining.total_seconds() / 60))
        logger.warning("login locked out username=%s ip=%s", key, ip)
        raise LockedOutError(f"Too many failed attempts. Try again in {minutes} minute{'s' if minutes != 1 else ''}.")

    row = conn.execute("SELECT user_id, username, role, password_hash FROM users WHERE username = ?", (key,)).fetchone()
    good = check_password_hash(row["password_hash"] if row else _DUMMY_HASH, password or "") and row is not None
    if not good:
        with conn:
            conn.execute("INSERT INTO login_failures(username, ip, failed_at) VALUES (?,?,?)", (key, ip, now.isoformat()))
        logger.warning("login failed username=%s ip=%s", key, ip)
        raise AuthenticationError(GENERIC_FAILURE)
    with conn:
        conn.execute("DELETE FROM login_failures WHERE username = ? AND ip = ?", (key, ip))
    logger.info("login ok username=%s role=%s ip=%s", row["username"], row["role"], ip)
    return {"user_id": row["user_id"], "username": row["username"], "role": row["role"]}


# ---------------------------------------------------------------- sessions
def create_session(conn, user_id, ip="", now=None):
    now = now or _now()
    token = secrets.token_urlsafe(32)
    with conn:
        conn.execute("DELETE FROM sessions WHERE created_at < ?", ((now - timedelta(hours=ABSOLUTE_HOURS)).isoformat(),))
        conn.execute("INSERT INTO sessions(token_hash, user_id, created_at, last_seen_at, ip) VALUES (?,?,?,?,?)",
                     (_digest(token), user_id, now.isoformat(), now.isoformat(), (ip or "")[:64]))
    return token


def lookup_session(conn, token, now=None):
    """Return the user dict for a live session token, extending it, or None if missing or expired."""
    now = now or _now()
    row = conn.execute("SELECT s.created_at, s.last_seen_at, u.user_id, u.username, u.role FROM sessions s"
                       " JOIN users u ON u.user_id = s.user_id WHERE s.token_hash = ?", (_digest(token),)).fetchone()
    if row is None:
        return None
    created, last = datetime.fromisoformat(row["created_at"]), datetime.fromisoformat(row["last_seen_at"])
    if now - created > timedelta(hours=ABSOLUTE_HOURS) or now - last > timedelta(minutes=IDLE_MINUTES):
        end_session(conn, token)
        return None
    if now - last > timedelta(seconds=60):                  # sliding expiry without a write on every request
        with conn:
            conn.execute("UPDATE sessions SET last_seen_at = ? WHERE token_hash = ?", (now.isoformat(), _digest(token)))
    return {"user_id": row["user_id"], "username": row["username"], "role": row["role"]}


def end_session(conn, token):
    with conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_digest(token),))


# ---------------------------------------------------------------- helpers
def safe_next(target):
    """Only allow redirects to a path on this site, never to another host."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return "/"
    parts = urlparse(target)
    return target if not parts.scheme and not parts.netloc else "/"


def load_or_create_secret(path):
    """Persist the session-signing key so logins survive a restart. File mode 600 where supported."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            value = fh.read().strip()
        if len(value) >= 32:
            return value
    except FileNotFoundError:
        pass
    value = secrets.token_hex(32)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(value)
    return value
