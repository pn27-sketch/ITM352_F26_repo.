"""
data_store.py - the only module that reads or writes the JSON data files.

Why it exists: keeping all file access in one place means the rest of the app
never deals with file paths or JSON errors directly, and a data problem always
turns into one friendly error message (core requirement 7).

Files (all in the data/ folder):
    questions.json   the question bank (read only)
    users.json       registered accounts, keyed by lowercase username
    scores.json      one record per finished quiz

AI use: drafted with Claude (Anthropic). Prompt summary: "Write a small module
that loads questions.json, users.json and scores.json for a Flask quiz app,
validates the question format, and raises a user-friendly error if a file is
missing, bad, or cannot be written."
"""
import json
import os

VALID_DIFFICULTIES = ("easy", "medium", "hard")
REQUIRED_QUESTION_KEYS = ("id", "difficulty", "topic", "question", "answers", "explanation")


class DataLoadError(Exception):
    """A data file is missing or malformed. The message is safe to show the user."""


class DataSaveError(Exception):
    """A data file could not be written. The message is safe to show the user."""


def _read_json(path, friendly_name):
    """Read one JSON file, turning any failure into a DataLoadError."""
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError:
        raise DataLoadError(f"The {friendly_name} file could not be found.")
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise DataLoadError(f"The {friendly_name} file is damaged and could not be read.")
    except OSError:
        raise DataLoadError(f"The {friendly_name} file could not be opened.")


def _write_json(path, data, friendly_name):
    """Write one JSON file, turning any failure into a DataSaveError."""
    try:
        with open(path, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=2)
    except OSError:
        raise DataSaveError(f"The {friendly_name} could not be saved. Please try again.")


# ---------------------------------------------------------------- questions

def _check_question(question):
    """Make sure one question has every field the quiz needs."""
    for key in REQUIRED_QUESTION_KEYS:
        if key not in question:
            raise DataLoadError("A question in the question file is missing information.")
    if question["difficulty"] not in VALID_DIFFICULTIES:
        raise DataLoadError("A question in the question file has an unknown difficulty.")
    answers = question["answers"]
    if not 2 <= len(answers) <= 4:
        raise DataLoadError("A question in the question file must have 2 to 4 answers.")
    if not any(answer.get("correct") for answer in answers):
        raise DataLoadError("A question in the question file has no correct answer.")


def load_questions(data_dir):
    """Return the full list of question dictionaries from questions.json."""
    questions = _read_json(os.path.join(data_dir, "questions.json"), "question")
    if not isinstance(questions, list) or not questions:
        raise DataLoadError("The question file is empty or in the wrong format.")
    for question in questions:
        _check_question(question)
    return questions


def questions_for_difficulty(questions, difficulty):
    """Return only the questions that belong to one difficulty level."""
    return [q for q in questions if q["difficulty"] == difficulty]


# ---------------------------------------------------------------- users

def load_users(data_dir):
    """Return the users dictionary. A missing file just means no one has registered yet."""
    path = os.path.join(data_dir, "users.json")
    if not os.path.exists(path):
        return {}
    return _read_json(path, "user account")


def save_users(data_dir, users):
    """Write the users dictionary back to users.json."""
    _write_json(os.path.join(data_dir, "users.json"), users, "account")


# ---------------------------------------------------------------- scores

def load_scores(data_dir):
    """Return every saved score record. A missing file just means no quiz has been finished yet."""
    path = os.path.join(data_dir, "scores.json")
    if not os.path.exists(path):
        return []
    scores = _read_json(path, "score history")
    if not isinstance(scores, list):
        raise DataLoadError("The score history file is in the wrong format.")
    return scores


def add_score(data_dir, record):
    """Append one finished-quiz record to scores.json."""
    scores = load_scores(data_dir)
    scores.append(record)
    _write_json(os.path.join(data_dir, "scores.json"), scores, "score")


def recent_scores(scores, username, limit=5):
    """One user's most recent records, newest first. Records are saved oldest-first."""
    mine = [record for record in scores if record["username"].lower() == username.lower()]
    return mine[::-1][:limit]
