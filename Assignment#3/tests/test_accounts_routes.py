"""Integration tests for registration, login and logout (core requirement 7).

AI use: drafted with Claude (Anthropic). Prompt summary: "Write Flask test-client tests for registration, login, logout and friendly error pages."
"""
import os

import app as quiz_app
from helpers import page_text, register


def test_logged_out_visitor_is_sent_to_login(client):
    response = client.get("/")
    assert response.status_code == 302 and response.headers["Location"].endswith("/login")


def test_registering_logs_you_in_and_shows_the_home_page(client):
    response = register(client, "Sam_1")
    assert response.status_code == 302
    home = page_text(client.get("/"))
    assert "Welcome, Sam_1!" in home
    assert all(f"Start {level}" in home for level in ("Easy", "Medium", "Hard"))


def test_invalid_registration_shows_every_error_and_saves_nothing(client, data_dir):
    response = client.post("/register", data={"username": "a!", "password": "short", "confirm": "nope"})
    body = page_text(response)
    assert response.status_code == 400
    assert "3-20 characters" in body and "letters, numbers and underscores" in body
    assert "8-128 characters" in body and "do not match" in body
    assert not os.path.exists(os.path.join(data_dir, "users.json"))


def test_failed_registration_keeps_the_username_but_never_the_password(client):
    body = page_text(client.post("/register", data={"username": "Sam_1", "password": "short1", "confirm": "short1"}))
    assert 'value="Sam_1"' in body and "short1" not in body


def test_duplicate_username_is_rejected_ignoring_case(client):
    register(client, "Sam_1")
    other = quiz_app.app.test_client()
    response = register(other, "SAM_1")
    assert response.status_code == 400 and "already taken" in page_text(response)


def test_password_is_stored_hashed(client, data_dir):
    register(client, "Sam_1", "gridiron22")
    with open(os.path.join(data_dir, "users.json")) as file:
        assert "gridiron22" not in file.read()


def test_wrong_password_and_unknown_user_get_the_same_message(client):
    register(client, "Sam_1")
    client.post("/logout")
    wrong = client.post("/login", data={"username": "Sam_1", "password": "wrongpass1"})
    unknown = client.post("/login", data={"username": "nobody", "password": "wrongpass1"})
    assert wrong.status_code == 401 and unknown.status_code == 401
    assert "Incorrect username or password." in page_text(wrong)
    assert "Incorrect username or password." in page_text(unknown)


def test_empty_login_gets_a_friendly_message(client):
    response = client.post("/login", data={"username": "", "password": ""})
    assert response.status_code == 400 and "Please enter your username and password." in page_text(response)


def test_login_works_with_any_capitalisation_and_keeps_the_display_name(client):
    register(client, "Sam_1")
    client.post("/logout")
    client.post("/login", data={"username": "sam_1", "password": "gridiron22"})
    assert "Welcome, Sam_1!" in page_text(client.get("/"))


def test_logout_needs_post_and_ends_the_session(logged_in_client):
    assert logged_in_client.get("/logout").status_code == 405
    logged_in_client.post("/logout")
    assert logged_in_client.get("/").status_code == 302


def test_unknown_page_shows_a_friendly_404(client):
    response = client.get("/no-such-page")
    assert response.status_code == 404 and "could not be found" in page_text(response)


def test_missing_question_file_shows_a_friendly_error_page(logged_in_client, data_dir):
    os.remove(os.path.join(data_dir, "questions.json"))
    response = logged_in_client.get("/")
    assert response.status_code == 500 and "question file could not be found" in page_text(response)


def test_damaged_question_file_shows_a_friendly_error_page(logged_in_client, data_dir):
    with open(os.path.join(data_dir, "questions.json"), "w") as file:
        file.write("{broken")
    response = logged_in_client.get("/")
    assert response.status_code == 500 and "damaged" in page_text(response)


def test_unwritable_user_file_shows_a_friendly_error_page(client, data_dir):
    os.mkdir(os.path.join(data_dir, "users.json"))  # a folder where the file should be
    response = register(client, "Newbie")
    assert response.status_code == 500 and "Something went wrong" in page_text(response)
