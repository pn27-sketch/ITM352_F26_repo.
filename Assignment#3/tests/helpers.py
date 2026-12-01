"""
helpers.py - small shared functions for the test files.

AI use: drafted with Claude (Anthropic). Prompt summary: "Write helper functions
for pytest tests of a Flask quiz app: register a user, play a whole quiz answering
a chosen number of questions correctly, and read the quiz state from the session."
"""
import html
import json
import os

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUESTIONS_FILE = os.path.join(PROJECT_DIR, "data", "questions.json")


def load_real_questions():
    """The real question bank, read straight from the file."""
    with open(QUESTIONS_FILE, encoding="utf-8") as file:
        return json.load(file)


def questions_by_id():
    return {question["id"]: question for question in load_real_questions()}


def page_text(response):
    """Page HTML with entities decoded, so "NFL&#39;s" can be compared with "NFL's"."""
    return html.unescape(response.get_data(as_text=True))


def register(client, username="Sam_1", password="gridiron22"):
    return client.post(
        "/register", data={"username": username, "password": password, "confirm": password}
    )


def correct_positions(question):
    return [i for i, answer in enumerate(question["answers"]) if answer["correct"]]


def wrong_positions(question):
    return [i for i, answer in enumerate(question["answers"]) if not answer["correct"]]


def quiz_state(client):
    """The quiz dictionary currently stored in this client's session cookie."""
    with client.session_transaction() as session:
        return session.get("quiz")


def answer_current_question(client, correct):
    """Answer the question the quiz is currently showing, right or wrong."""
    state = quiz_state(client)
    question = questions_by_id()[state["order"][len(state["results"])]]
    positions = correct_positions(question) if correct else wrong_positions(question)
    return client.post(
        "/quiz/answer", data={"question_id": question["id"], "answer": str(positions[0])}
    )


def play_quiz(client, difficulty, number_correct):
    """Play all 8 questions. The first `number_correct` are answered correctly, the rest wrongly."""
    client.post("/quiz/start", data={"difficulty": difficulty})
    for number in range(8):
        answer_current_question(client, correct=number < number_correct)
    return quiz_state(client)


def scores_in_file(data_dir):
    path = os.path.join(data_dir, "scores.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as file:
        return json.load(file)
