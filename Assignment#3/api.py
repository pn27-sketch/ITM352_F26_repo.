"""
api.py - the logic behind the JSON API (core requirement 5).

The routes themselves are in app.py. This file holds the parts that are not
about Flask: hiding the answers from question data, and checking a submitted score.

AI use: drafted with Claude (Anthropic). Prompt summary: "Write helpers for a
quiz REST API: a function that strips correct-answer flags and explanations
from a question before sending it to a client, and a strict validator for a
submitted score (difficulty, correct, total, seconds) that returns a list of
friendly error messages."
"""
import quiz

MAX_SECONDS = 24 * 60 * 60  # a quiz that "took" more than a day is not believable


def public_question(question):
    """A question as the API sends it: no `correct` flags and no explanation,
    because either one would give the answer away to anyone calling the API."""
    return {
        "id": question["id"],
        "difficulty": question["difficulty"],
        "topic": question["topic"],
        "question": question["question"],
        "answers": [{"text": answer["text"]} for answer in question["answers"]],
    }


def _is_whole_number(value):
    """True for 5, False for 5.0, "5" and True. (In Python, True counts as an int, so rule it out.)"""
    return isinstance(value, int) and not isinstance(value, bool)


def validate_score_submission(payload, question_counts):
    """Check a submitted score. question_counts is {"easy": 8, "medium": 8, "hard": 8}.

    Returns (clean_values, errors). errors is a list of messages and is empty when
    the submission is acceptable. points are never taken from the client: the server
    works them out from `correct` and the difficulty.
    """
    if not isinstance(payload, dict):
        return None, ["Send a JSON object with difficulty, correct, total and seconds."]

    errors = []
    difficulty = payload.get("difficulty")
    if difficulty not in quiz.POINTS_PER_LEVEL:
        errors.append("difficulty must be one of: easy, medium, hard.")

    values = {}
    for field in ("correct", "total", "seconds"):
        if _is_whole_number(payload.get(field)):
            values[field] = payload[field]
        else:
            errors.append(f"{field} must be a whole number.")

    if errors:
        return None, errors

    if values["total"] != question_counts.get(difficulty):
        errors.append(f"total must be {question_counts.get(difficulty)} for the {difficulty} level.")
    elif not 0 <= values["correct"] <= values["total"]:
        errors.append("correct must be between 0 and total.")
    if not 0 <= values["seconds"] <= MAX_SECONDS:
        errors.append(f"seconds must be between 0 and {MAX_SECONDS}.")
    if errors:
        return None, errors

    clean = {
        "difficulty": difficulty,
        "correct": values["correct"],
        "total": values["total"],
        "seconds": values["seconds"],
    }
    return clean, []
