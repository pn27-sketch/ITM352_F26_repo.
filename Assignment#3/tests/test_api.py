"""Integration tests for the JSON API (core requirement 5).

AI use: drafted with Claude (Anthropic). Prompt summary: "Write Flask test-client tests for a login-protected JSON API for questions and scores, including validation and hidden correct answers."
"""
import json
import os

import app as quiz_app
from helpers import questions_by_id, register, scores_in_file

GOOD_SCORE = {"difficulty": "medium", "correct": 5, "total": 8, "seconds": 90}


def test_every_api_route_needs_a_login_and_answers_in_json(client):
    for method, url in (("get", "/api/questions"), ("get", "/api/scores"), ("post", "/api/scores")):
        response = getattr(client, method)(url)
        assert response.status_code == 401, url
        assert response.get_json() == {"errors": ["Login required."]}


# ---- GET /api/questions
def test_questions_come_back_without_correct_flags_or_explanations(logged_in_client):
    response = logged_in_client.get("/api/questions")
    body = response.get_data(as_text=True)
    data = response.get_json()
    assert response.status_code == 200 and data["count"] == 24 and len(data["questions"]) == 24
    assert "correct" not in body and "explanation" not in body
    for question in data["questions"]:
        assert set(question) == {"id", "difficulty", "topic", "question", "answers"}
        assert all(set(answer) == {"text"} for answer in question["answers"])


def test_questions_can_be_filtered_by_difficulty(logged_in_client):
    for level in ("easy", "medium", "hard"):
        data = logged_in_client.get(f"/api/questions?difficulty={level}").get_json()
        assert data["count"] == 8 and all(q["difficulty"] == level for q in data["questions"])


def test_questions_reject_an_unknown_difficulty(logged_in_client):
    response = logged_in_client.get("/api/questions?difficulty=extreme")
    assert response.status_code == 400 and "difficulty must be one of" in response.get_json()["errors"][0]


def test_questions_report_a_missing_question_file_as_json(logged_in_client, data_dir):
    os.remove(os.path.join(data_dir, "questions.json"))
    response = logged_in_client.get("/api/questions")
    assert response.status_code == 500 and "could not be found" in response.get_json()["errors"][0]


def test_the_api_still_has_all_the_question_text_the_game_needs(logged_in_client):
    real = questions_by_id()["hard-2"]
    sent = {q["id"]: q for q in logged_in_client.get("/api/questions").get_json()["questions"]}["hard-2"]
    assert sent["question"] == real["question"]
    assert [a["text"] for a in sent["answers"]] == [a["text"] for a in real["answers"]]


# ---- POST /api/scores
def test_posting_a_valid_score_saves_it_and_returns_201(logged_in_client, data_dir):
    response = logged_in_client.post("/api/scores", json=GOOD_SCORE)
    record = response.get_json()["score"]
    assert response.status_code == 201
    assert (record["score"], record["max_score"], record["username"]) == (10, 16, "Sam_1")
    assert scores_in_file(data_dir) == [record]


def test_the_server_works_out_points_and_ignores_a_username_or_score_in_the_body(logged_in_client):
    cheat = dict(GOOD_SCORE, username="someone_else", score=9999, max_score=1)
    record = logged_in_client.post("/api/scores", json=cheat).get_json()["score"]
    assert record["username"] == "Sam_1" and record["score"] == 10 and record["max_score"] == 16


def test_invalid_scores_are_rejected_with_messages_and_not_saved(logged_in_client, data_dir):
    bad_bodies = [
        dict(GOOD_SCORE, difficulty="extreme"),
        dict(GOOD_SCORE, correct=9),
        dict(GOOD_SCORE, correct=-1),
        dict(GOOD_SCORE, total=5),
        dict(GOOD_SCORE, seconds=-5),
        dict(GOOD_SCORE, seconds=10 ** 9),
        dict(GOOD_SCORE, correct="5"),
        dict(GOOD_SCORE, correct=5.5),
        dict(GOOD_SCORE, correct=True),
        {"difficulty": "medium"},
        {},
        [1, 2, 3],
    ]
    for body in bad_bodies:
        response = logged_in_client.post("/api/scores", json=body)
        assert response.status_code == 400, body
        assert response.get_json()["errors"], body
    assert scores_in_file(data_dir) == []


def test_a_body_that_is_not_json_is_rejected(logged_in_client):
    response = logged_in_client.post("/api/scores", data="difficulty=easy")
    assert response.status_code == 400 and "valid JSON" in response.get_json()["errors"][0]
    response = logged_in_client.post("/api/scores", data="{oops", content_type="application/json")
    assert response.status_code == 400


def test_posting_a_score_reports_a_save_failure_as_json(logged_in_client, data_dir):
    os.mkdir(os.path.join(data_dir, "scores.json"))
    response = logged_in_client.post("/api/scores", json=GOOD_SCORE)
    assert response.status_code == 500 and response.get_json()["errors"]


# ---- GET /api/scores
def test_scores_list_is_newest_first_limited_and_private(logged_in_client):
    for correct in range(6):
        logged_in_client.post("/api/scores", json=dict(GOOD_SCORE, correct=correct))
    pat = quiz_app.app.test_client()
    register(pat, "Pat")
    pat.post("/api/scores", json=dict(GOOD_SCORE, correct=8))

    mine = logged_in_client.get("/api/scores?limit=3").get_json()
    assert mine["username"] == "Sam_1" and mine["count"] == 3
    assert [s["correct"] for s in mine["scores"]] == [5, 4, 3]
    assert [s["correct"] for s in pat.get("/api/scores").get_json()["scores"]] == [8]
    assert logged_in_client.get("/api/scores").get_json()["count"] == 6


def test_scores_list_is_empty_for_a_new_user(logged_in_client):
    assert logged_in_client.get("/api/scores").get_json() == {"username": "Sam_1", "count": 0, "scores": []}


def test_scores_list_rejects_a_bad_limit(logged_in_client):
    for bad in ("0", "101", "abc", "-3", "2.5"):
        response = logged_in_client.get(f"/api/scores?limit={bad}")
        assert response.status_code == 400, bad


def test_a_quiz_played_on_the_website_shows_up_in_the_api(logged_in_client):
    from helpers import play_quiz
    play_quiz(logged_in_client, "hard", 2)
    saved = logged_in_client.get("/api/scores").get_json()["scores"][0]
    assert (saved["difficulty"], saved["correct"], saved["score"], saved["max_score"]) == ("hard", 2, 6, 24)


# ---- other API behaviour
def test_unknown_api_address_and_wrong_method_answer_in_json(logged_in_client):
    missing = logged_in_client.get("/api/nothing")
    assert missing.status_code == 404 and "errors" in missing.get_json()
    wrong_method = logged_in_client.delete("/api/scores")
    assert wrong_method.status_code == 405 and "errors" in wrong_method.get_json()
    assert json.loads(logged_in_client.get("/api/questions").get_data())["count"] == 24
