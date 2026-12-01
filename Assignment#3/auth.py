"""
auth.py - creating accounts and checking logins.

Passwords are never stored. We store a one-way "hash" made by werkzeug, and
at login we hash the typed password the same way and compare the results.

AI use: drafted with Claude (Anthropic). Prompt summary: "Write register_user
and authenticate functions for a JSON-file user store using werkzeug password
hashing. Usernames should be case-insensitive."
"""
from werkzeug.security import check_password_hash, generate_password_hash

import data_store

LOGIN_ERROR = "Incorrect username or password."


def register_user(data_dir, username, password):
    """Add a new account. Returns an error message, or None if it worked."""
    users = data_store.load_users(data_dir)
    key = username.lower()  # "Sam" and "sam" are the same account
    if key in users:
        return "That username is already taken. Please choose another."
    users[key] = {
        "username": username,  # keeps the capitalisation the person chose
        "password_hash": generate_password_hash(password),
    }
    data_store.save_users(data_dir, users)
    return None


def authenticate(data_dir, username, password):
    """Check a login. Returns the stored display name, or None if it failed."""
    user = data_store.load_users(data_dir).get(username.lower())
    # Same message for "no such user" and "wrong password" so the form does not
    # reveal which usernames exist.
    if user is None or not check_password_hash(user["password_hash"], password):
        return None
    return user["username"]
