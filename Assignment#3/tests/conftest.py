"""
conftest.py - fixtures shared by every test file.

A fixture is a function pytest runs for you; a test gets its result just by
naming it as a parameter. These fixtures give every test its own empty data
folder, so tests never touch the real data/ files and never affect each other.

AI use: drafted with Claude (Anthropic). Prompt summary: "Write pytest fixtures
that point a Flask app's DATA_DIR setting at a temporary folder holding a copy
of questions.json, and give back a test client (logged out and logged in)."
"""
import shutil

import pytest

import app as quiz_app
from helpers import QUESTIONS_FILE, register


@pytest.fixture
def data_dir(tmp_path):
    """A temporary data folder containing a copy of the real questions.json."""
    shutil.copy(QUESTIONS_FILE, tmp_path / "questions.json")
    return str(tmp_path)


@pytest.fixture
def client(data_dir):
    """A logged-out test client whose app reads and writes only the temporary folder."""
    original = quiz_app.app.config["DATA_DIR"]
    quiz_app.app.config["DATA_DIR"] = data_dir
    yield quiz_app.app.test_client()
    quiz_app.app.config["DATA_DIR"] = original  # put the real setting back after the test


@pytest.fixture
def logged_in_client(client):
    """A test client that has already registered (and so is logged in) as Sam_1."""
    register(client)
    return client
