"""
validation.py - input rules for the registration and login forms.

Each function returns a list of plain-English error messages. An empty list
means the input is acceptable (core requirement 7).

AI use: drafted with Claude (Anthropic). Prompt summary: "Write username and
password validation functions that return a list of friendly error messages,
using only basic string methods (no regular expressions)."
"""

USERNAME_MIN, USERNAME_MAX = 3, 20
PASSWORD_MIN, PASSWORD_MAX = 8, 128


def validate_username(username):
    """Usernames: 3-20 characters, letters, numbers and underscores only."""
    errors = []
    if not USERNAME_MIN <= len(username) <= USERNAME_MAX:
        errors.append(f"Username must be {USERNAME_MIN}-{USERNAME_MAX} characters long.")
    # Removing underscores first lets isalnum() check "letters and numbers only".
    if not username.replace("_", "").isalnum() or not username.isascii():
        errors.append("Username can only contain letters, numbers and underscores.")
    return errors


def validate_password(password, confirm):
    """Passwords: 8+ characters with at least one letter and one number, and they must match."""
    errors = []
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        errors.append(f"Password must be {PASSWORD_MIN}-{PASSWORD_MAX} characters long.")
    if not any(char.isalpha() for char in password) or not any(char.isdigit() for char in password):
        errors.append("Password must contain at least one letter and one number.")
    if password != confirm:
        errors.append("The two passwords do not match.")
    return errors


def validate_registration(username, password, confirm):
    """All registration checks together."""
    return validate_username(username) + validate_password(password, confirm)
