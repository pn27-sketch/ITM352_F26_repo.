"""
Integration tests for playing a whole quiz through the website.
Covers core requirements 1, 2, 3, 6, 7 and individual requirements 4, 7, 8, 9.

AI use: drafted with Claude (Anthropic). Prompt summary: "Write Flask test-client tests that play whole quizzes: scoring, feedback, progress bar, results, review, score saving and data-error handling."
"""
import json
import os
import re

import quiz
from helpers import (
    answer_current_question, correct_positions, page_text, play_quiz, questions_by_id,
    quiz_state, register, scores_in_file,
)
import app as quiz_app


def force_first_question(client, question_id):
    """Rearrange the session so a chosen question is asked first (lets a test target one question)."""
    state = quiz_state(client)
    state["order"] = [question_id] + [i for i in state["order"] if i != question_id]
    with client.session_transaction() as session:
        session["quiz"] = state


# ---- access and starting
def test_every_quiz_page_needs_a_login(client):
    for method, url in (("get", "/quiz"), ("get", "/quiz/feedback"), ("get", "/quiz/results"),
                        ("get", "/quiz/review"), ("post", "/quiz/start"), ("post", "/quiz/answer")):
        response = getattr(client, method)(url)
        assert response.status_code == 302 and response.headers["Location"].endswith("/login"), url


def test_invalid_or_missing_difficulty_is_rejected(logged_in_client):
    for data in ({"difficulty": "extreme"}, {}):
        response = logged_in_client.post("/quiz/start", data=data)
        assert response.status_code == 400
    assert "choose Easy, Medium or Hard" in page_text(response)


def test_each_difficulty_gives_that_levels_8_questions(logged_in_client):
    for level in ("easy", "medium", "hard"):
        logged_in_client.post("/quiz/start", data={"difficulty": level})
        order = quiz_state(logged_in_client)["order"]
        assert len(order) == 8 and all(question_id.startswith(level) for question_id in order)


def test_the_question_page_shows_the_stored_shuffled_answer_order(logged_in_client):
    logged_in_client.post("/quiz/start", data={"difficulty": "medium"})
    state = quiz_state(logged_in_client)
    page = logged_in_client.get("/quiz")
    shown = [int(value) for value in re.findall(r'name="answer" value="(\d+)"', page.get_data(as_text=True))]
    assert shown == state["answer_orders"][state["order"][0]]
    assert "Question 1 of 8" in page_text(page)
    assert questions_by_id()[state["order"][0]]["question"] in page_text(page)


def test_two_quizzes_are_not_in_the_same_order(logged_in_client):
    orders = set()
    for _ in range(5):
        logged_in_client.post("/quiz/start", data={"difficulty": "easy"})
        orders.add(tuple(quiz_state(logged_in_client)["order"]))
    assert len(orders) > 1


def test_restarting_throws_away_the_old_quiz(logged_in_client):
    play_quiz(logged_in_client, "easy", 3)
    logged_in_client.post("/quiz/start", data={"difficulty": "hard"})
    state = quiz_state(logged_in_client)
    assert state["results"] == [] and state["difficulty"] == "hard"


# ---- answering
def test_submitting_without_choosing_or_with_junk_is_refused_and_not_counted(logged_in_client):
    logged_in_client.post("/quiz/start", data={"difficulty": "easy"})
    question_id = quiz_state(logged_in_client)["order"][0]
    for data in ({"question_id": question_id}, {"question_id": question_id, "answer": "abc"},
                 {"question_id": question_id, "answer": "9"}):
        response = logged_in_client.post("/quiz/answer", data=data)
        assert response.status_code == 400
    assert "choose an answer" in page_text(response)
    assert quiz_state(logged_in_client)["results"] == []


def test_an_answer_for_the_wrong_question_is_ignored(logged_in_client):
    logged_in_client.post("/quiz/start", data={"difficulty": "easy"})
    other_id = quiz_state(logged_in_client)["order"][3]
    response = logged_in_client.post("/quiz/answer", data={"question_id": other_id, "answer": "0"})
    assert response.status_code == 302 and quiz_state(logged_in_client)["results"] == []


def test_double_submitting_does_not_count_an_answer_twice(logged_in_client):
    logged_in_client.post("/quiz/start", data={"difficulty": "easy"})
    state = quiz_state(logged_in_client)
    question = questions_by_id()[state["order"][0]]
    data = {"question_id": question["id"], "answer": str(correct_positions(question)[0])}
    logged_in_client.post("/quiz/answer", data=data)
    logged_in_client.post("/quiz/answer", data=data)
    assert len(quiz_state(logged_in_client)["results"]) == 1


def test_points_follow_the_difficulty(logged_in_client):
    for level, points in (("easy", 1), ("medium", 2), ("hard", 3)):
        state = play_quiz(logged_in_client, level, 5)
        assert quiz.total_points(state) == 5 * points


def test_either_correct_answer_is_accepted_and_the_other_is_shown(logged_in_client):
    for position_index in (0, 1):
        logged_in_client.post("/quiz/start", data={"difficulty": "easy"})
        force_first_question(logged_in_client, "easy-5")
        question = questions_by_id()["easy-5"]
        position = correct_positions(question)[position_index]
        logged_in_client.post("/quiz/answer", data={"question_id": "easy-5", "answer": str(position)})
        feedback = page_text(logged_in_client.get("/quiz/feedback"))
        assert "Correct!" in feedback and "Also correct" in feedback


# ---- feedback, progress, visual feedback (individual requirements 7, 8, 9)
def test_wrong_answer_feedback_is_red_with_the_correct_answer_green_and_an_explanation(logged_in_client):
    logged_in_client.post("/quiz/start", data={"difficulty": "medium"})
    answer_current_question(logged_in_client, correct=False)
    raw = logged_in_client.get("/quiz/feedback").get_data(as_text=True)
    text = page_text(logged_in_client.get("/quiz/feedback"))
    assert "Not quite." in text and "feedback-wrong" in raw
    assert raw.count("answer-row wrong picked") == 1 and "answer-row correct" in raw
    assert "Your answer: incorrect" in text and "Correct answer" in text
    question_id = quiz_state(logged_in_client)["results"][0]["id"]
    assert questions_by_id()[question_id]["explanation"] in text


def test_correct_answer_feedback_is_green_only(logged_in_client):
    logged_in_client.post("/quiz/start", data={"difficulty": "medium"})
    answer_current_question(logged_in_client, correct=True)
    raw = logged_in_client.get("/quiz/feedback").get_data(as_text=True)
    assert "answer-row correct picked" in raw and "answer-row wrong" not in raw and "feedback-correct" in raw


def test_progress_bar_fills_as_questions_are_answered(logged_in_client):
    logged_in_client.post("/quiz/start", data={"difficulty": "medium"})
    first_page = logged_in_client.get("/quiz").get_data(as_text=True)
    assert 'role="progressbar"' in first_page and 'aria-valuenow="0"' in first_page
    answer_current_question(logged_in_client, correct=True)
    feedback = logged_in_client.get("/quiz/feedback").get_data(as_text=True)
    assert "--from: 0%" in feedback and "--to: 12%" in feedback
    assert 'aria-valuenow="12"' in logged_in_client.get("/quiz").get_data(as_text=True)
    for _ in range(7):
        answer_current_question(logged_in_client, correct=True)
    final = logged_in_client.get("/quiz/feedback").get_data(as_text=True)
    assert "--to: 100%" in final and "See my results" in final


def test_the_next_question_link_appears_until_the_last_one(logged_in_client):
    logged_in_client.post("/quiz/start", data={"difficulty": "easy"})
    answer_current_question(logged_in_client, correct=True)
    assert "Next question" in page_text(logged_in_client.get("/quiz/feedback"))


# ---- results, saving and history (core requirement 6)
def test_results_show_score_counts_time_and_topics(logged_in_client):
    play_quiz(logged_in_client, "medium", 4)
    page = page_text(logged_in_client.get("/quiz/results"))
    assert "8 / 16 points" in page
    assert re.search(r"<strong>4</strong>\s*correct", page) and re.search(r"<strong>4</strong>\s*incorrect", page)
    assert re.search(r"<strong>\d+ (sec|min \d+ sec)</strong>\s*time taken", page)
    assert "Areas for improvement" in page and "Score by topic" in page


def test_areas_for_improvement_name_the_topics_that_were_missed(logged_in_client):
    state = play_quiz(logged_in_client, "medium", 0)  # miss everything
    page = page_text(logged_in_client.get("/quiz/results"))
    by_id = questions_by_id()
    for topic in {by_id[result["id"]]["topic"] for result in state["results"]}:
        assert topic in page
    assert "Perfect round" not in page


def test_a_perfect_quiz_has_no_weak_topics_and_nothing_to_review(logged_in_client):
    play_quiz(logged_in_client, "easy", 8)
    page = page_text(logged_in_client.get("/quiz/results"))
    assert "8 / 8 points" in page and "Perfect round" in page and "Review missed" not in page
    assert "did not miss any" in page_text(logged_in_client.get("/quiz/review"))


def test_a_finished_quiz_is_saved_once(logged_in_client, data_dir):
    play_quiz(logged_in_client, "medium", 4)
    for _ in range(3):  # looking at pages again must not save again
        logged_in_client.get("/quiz/results")
        logged_in_client.get("/quiz/review")
    logged_in_client.post("/quiz/answer", data={"question_id": "x", "answer": "0"})
    saved = scores_in_file(data_dir)
    assert len(saved) == 1
    record = saved[0]
    assert (record["username"], record["difficulty"], record["score"], record["max_score"]) == ("Sam_1", "medium", 8, 16)
    assert (record["correct"], record["total"]) == (4, 8) and isinstance(record["seconds"], int)


def test_history_is_newest_first_and_private_to_each_user(logged_in_client, data_dir):
    play_quiz(logged_in_client, "medium", 4)
    play_quiz(logged_in_client, "hard", 0)
    pat = quiz_app.app.test_client()
    register(pat, "Pat")
    play_quiz(pat, "easy", 8)

    sam_page = page_text(logged_in_client.get("/quiz/results"))
    assert 0 < sam_page.find("Hard") < sam_page.find("Medium") and "Easy" not in sam_page.split("Your recent scores")[1]
    pat_page = page_text(pat.get("/quiz/results"))
    assert "Easy" in pat_page.split("Your recent scores")[1] and "Medium" not in pat_page
    assert len(scores_in_file(data_dir)) == 3


# ---- review (individual requirement 9)
def test_review_lists_only_the_missed_questions_with_explanations(logged_in_client):
    state = play_quiz(logged_in_client, "medium", 4)
    page = page_text(logged_in_client.get("/quiz/review"))
    by_id = questions_by_id()
    missed = [r["id"] for r in state["results"] if not r["correct"]]
    right = [r["id"] for r in state["results"] if r["correct"]]
    assert "4 of 8 missed" in page
    for question_id in missed:
        assert by_id[question_id]["question"] in page and by_id[question_id]["explanation"] in page
        assert f"Question {state['order'].index(question_id) + 1}:" in page
    for question_id in right:
        assert by_id[question_id]["question"] not in page
    assert "Your answer: incorrect" in page and "Correct answer" in page


def test_results_and_review_are_not_available_mid_quiz(logged_in_client):
    logged_in_client.post("/quiz/start", data={"difficulty": "easy"})
    answer_current_question(logged_in_client, correct=True)
    for url in ("/quiz/results", "/quiz/review"):
        response = logged_in_client.get(url)
        assert response.status_code == 302 and response.headers["Location"].endswith("/quiz")


# ---- when data goes wrong (core requirement 7)
def test_corrupt_score_file_still_shows_results_with_a_warning(logged_in_client, data_dir):
    with open(os.path.join(data_dir, "scores.json"), "w") as file:
        file.write("{broken")
    play_quiz(logged_in_client, "easy", 8)
    response = logged_in_client.get("/quiz/results")
    page = page_text(response)
    assert response.status_code == 200 and "8 / 8 points" in page
    assert "could not be saved" in page and "score history could not be loaded" in page
    with open(os.path.join(data_dir, "scores.json")) as file:
        assert file.read() == "{broken"  # the bad file is left alone, not overwritten


def test_unreadable_score_path_still_shows_results(logged_in_client, data_dir):
    os.mkdir(os.path.join(data_dir, "scores.json"))
    play_quiz(logged_in_client, "easy", 8)
    response = logged_in_client.get("/quiz/results")
    assert response.status_code == 200 and "could not be saved" in page_text(response)


def test_question_file_deleted_mid_quiz_gives_a_friendly_error(logged_in_client, data_dir):
    logged_in_client.post("/quiz/start", data={"difficulty": "easy"})
    os.remove(os.path.join(data_dir, "questions.json"))
    response = logged_in_client.get("/quiz")
    assert response.status_code == 500 and "could not be found" in page_text(response)


def test_question_removed_mid_quiz_clears_the_quiz(logged_in_client, data_dir):
    logged_in_client.post("/quiz/start", data={"difficulty": "easy"})
    missing = quiz_state(logged_in_client)["order"][0]
    remaining = [q for q in questions_by_id().values() if q["id"] != missing]
    with open(os.path.join(data_dir, "questions.json"), "w") as file:
        json.dump(remaining, file)
    response = logged_in_client.get("/quiz")
    assert response.status_code == 500 and "start a new one" in page_text(response)
    assert quiz_state(logged_in_client) is None


def test_a_level_with_no_questions_gives_a_friendly_error(logged_in_client, data_dir):
    easy_and_medium = [q for q in questions_by_id().values() if q["difficulty"] != "hard"]
    with open(os.path.join(data_dir, "questions.json"), "w") as file:
        json.dump(easy_and_medium, file)
    response = logged_in_client.post("/quiz/start", data={"difficulty": "hard"})
    assert response.status_code == 500 and "no hard questions" in page_text(response)


def test_the_session_cookie_stays_under_the_4kb_browser_limit(logged_in_client):
    logged_in_client.post("/quiz/start", data={"difficulty": "hard"})
    response = answer_current_question(logged_in_client, correct=True)
    assert all(len(header) < 4000 for header in response.headers.getlist("Set-Cookie"))
