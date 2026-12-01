"""Unit tests for auth.py - creating accounts and checking logins (core requirement 7).

AI use: drafted with Claude (Anthropic). Prompt summary: "Write pytest tests for register and login functions that use password hashing."
"""
import json
import os

import auth


def test_register_stores_a_hash_not_the_password(tmp_path):
    data_dir = str(tmp_path)
    assert auth.register_user(data_dir, "Sam_1", "gridiron22") is None
    with open(os.path.join(data_dir, "users.json")) as file:
        stored = json.load(file)
    assert "gridiron22" not in json.dumps(stored)
    assert stored["sam_1"]["password_hash"] != "gridiron22"


def test_duplicate_username_rejected_ignoring_case(tmp_path):
    data_dir = str(tmp_path)
    auth.register_user(data_dir, "Sam_1", "gridiron22")
    message = auth.register_user(data_dir, "SAM_1", "gridiron22")
    assert message is not None and "already taken" in message


def test_authenticate_success_returns_the_display_name(tmp_path):
    data_dir = str(tmp_path)
    auth.register_user(data_dir, "Sam_1", "gridiron22")
    assert auth.authenticate(data_dir, "Sam_1", "gridiron22") == "Sam_1"
    assert auth.authenticate(data_dir, "sam_1", "gridiron22") == "Sam_1"  # case-insensitive


def test_authenticate_fails_for_wrong_password_and_unknown_user(tmp_path):
    data_dir = str(tmp_path)
    auth.register_user(data_dir, "Sam_1", "gridiron22")
    assert auth.authenticate(data_dir, "Sam_1", "wrong-pass1") is None
    assert auth.authenticate(data_dir, "nobody", "gridiron22") is None
