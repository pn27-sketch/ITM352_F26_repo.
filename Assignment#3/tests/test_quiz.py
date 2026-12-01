"""Unit tests for quiz.py - shuffling, grading, scoring (core requirements 2, 3 and 6; individual requirement 4).

AI use: drafted with Claude (Anthropic). Prompt summary: "Write pytest unit tests for quiz shuffling, grading, difficulty-based scoring, topic summary and formatting."
"""
import random

import pytest

import quiz
from helpers import correct_positions, load_real_questions, questions_by_id, quiz_state, wrong_positions


def level_questions(level):
    return [q for q in load_real_questions() if q["difficulty"] == level]


# ---- shuffling (core requirement 2)
def test_same_seed_gives_same_order():
    first = quiz.new_quiz(level_questions("medium"), "medium", random.Random(1))
    again = quiz.new_quiz(level_questions("medium"), "medium", random.Random(1))
    assert first["order"] == again["order"]


def test_different_seeds_give_different_question_order():
    first = quiz.new_quiz(level_questions("medium"), "medium", random.Random(1))
    second = quiz.new_quiz(level_questions("medium"), "medium", random.Random(2))
    assert first["order"] != second["order"]


def test_every_question_is_asked_exactly_once():
    state = quiz.new_quiz(level_questions("hard"), "hard", random.Random(3))
    assert sorted(state["order"]) == [f"hard-{n}" for n in range(1, 9)]


def test_shuffling_does_not_change_the_original_list():
    questions = level_questions("easy")
    before = [q["id"] for q in questions]
    quiz.new_quiz(questions, "easy", random.Random(4))
    assert [q["id"] for q in questions] == before


def test_answer_orders_contain_every_answer_once_and_are_sometimes_shuffled():
    state = quiz.new_quiz(level_questions("medium"), "medium", random.Random(1))
    by_id = questions_by_id()
    for question_id, positions in state["answer_orders"].items():
        assert sorted(positions) == list(range(len(by_id[question_id]["answers"])))
    assert any(positions != sorted(positions) for positions in state["answer_orders"].values())


def test_shuffled_answers_pair_each_text_with_its_original_position():
    question = questions_by_id()["medium-1"]
    state = quiz.new_quiz([question], "medium", random.Random(5))
    for position, text in quiz.shuffled_answers(question, state):
        assert question["answers"][position]["text"] == text


# ---- input checking
def test_parse_choice_rejects_bad_values():
    question = questions_by_id()["medium-1"]
    for bad in (None, "", "abc", "-1", "4", "99", "1.5"):
        assert quiz.parse_choice(bad, question) is None, bad


def test_parse_choice_accepts_valid_positions():
    question = questions_by_id()["medium-1"]
    assert [quiz.parse_choice(str(i), question) for i in range(4)] == [0, 1, 2, 3]


# ---- grading and difficulty scoring (individual requirement 4)
def test_points_per_level_are_1_2_3():
    assert quiz.POINTS_PER_LEVEL == {"easy": 1, "medium": 2, "hard": 3}


def test_correct_answer_earns_the_level_points_and_wrong_earns_none():
    for level, points in quiz.POINTS_PER_LEVEL.items():
        question = level_questions(level)[0]
        state = quiz.new_quiz([question], level, random.Random(1))
        right = quiz.record_answer(state, question, correct_positions(question)[0])
        assert right["correct"] and right["points"] == points

        state = quiz.new_quiz([question], level, random.Random(1))
        wrong = quiz.record_answer(state, question, wrong_positions(question)[0])
        assert not wrong["correct"] and wrong["points"] == 0


def test_either_correct_answer_counts_on_the_pick_one_questions():
    for level in ("easy", "medium", "hard"):
        question = questions_by_id()[f"{level}-5"]
        positions = correct_positions(question)
        assert len(positions) == 2
        for position in positions:
            state = quiz.new_quiz([question], level, random.Random(1))
            assert quiz.record_answer(state, question, position)["correct"]


def test_totals_and_finishing():
    questions = level_questions("medium")[:2]
    state = quiz.new_quiz(questions, "medium", random.Random(1))
    assert not quiz.is_finished(state)
    first = quiz.find_question(questions, quiz.current_question_id(state))
    quiz.record_answer(state, first, correct_positions(first)[0])
    assert not quiz.is_finished(state) and "finished_at" not in state
    second = quiz.find_question(questions, quiz.current_question_id(state))
    quiz.record_answer(state, second, wrong_positions(second)[0])
    assert quiz.is_finished(state) and "finished_at" in state
    assert quiz.total_points(state) == 2
    assert quiz.correct_count(state) == 1
    assert quiz.max_points(state) == 4


# ---- feedback, results, formatting (core requirement 6; individual requirement 9)
def test_answer_rows_for_a_correct_pick_on_a_two_answer_question():
    question = questions_by_id()["medium-5"]
    rows = quiz.answer_rows(question, [2, 0, 1, 3], 0)
    assert [(row["status"], row["label"]) for row in rows] == [
        ("correct", "Also correct"), ("correct", "Your answer: correct"), ("neutral", ""), ("neutral", ""),
    ]


def test_answer_rows_for_a_wrong_pick_show_the_correct_answers():
    question = questions_by_id()["medium-5"]
    rows = quiz.answer_rows(question, [0, 1, 2, 3], 1)
    assert [(row["status"], row["label"]) for row in rows] == [
        ("correct", "Correct answer"), ("wrong", "Your answer: incorrect"),
        ("correct", "Correct answer"), ("neutral", ""),
    ]


def test_topic_summary_lists_the_weakest_topic_first():
    pairs = [
        ({"correct": True}, {"topic": "A"}), ({"correct": False}, {"topic": "A"}),
        ({"correct": False}, {"topic": "B"}), ({"correct": True}, {"topic": "C"}),
    ]
    summary = quiz.topic_summary(pairs)
    assert [(t["topic"], t["correct"], t["total"], t["percent"]) for t in summary] == [
        ("B", 0, 1, 0), ("A", 1, 2, 50), ("C", 1, 1, 100),
    ]


def test_format_duration():
    assert quiz.format_duration(0) == "0 sec"
    assert quiz.format_duration(49) == "49 sec"
    assert quiz.format_duration(60) == "1 min 0 sec"
    assert quiz.format_duration(83) == "1 min 23 sec"


def test_percent_complete_for_the_progress_bar():
    assert [quiz.percent_complete(done, 8) for done in range(9)] == [0, 12, 25, 37, 50, 62, 75, 87, 100]
    assert quiz.percent_complete(0, 0) == 0


def test_make_score_record_works_out_points_itself():
    record = quiz.make_score_record("Sam", "hard", 5, 8, 90)
    assert record["score"] == 15 and record["max_score"] == 24
    assert (record["username"], record["difficulty"], record["correct"], record["total"], record["seconds"]) == ("Sam", "hard", 5, 8, 90)
    assert record["completed_at"].endswith("+00:00")


# ---- assertions: they fire only when OUR code misuses a function, never because of user input
def finished_one_question_quiz():
    question = questions_by_id()["easy-1"]
    state = quiz.new_quiz([question], "easy", random.Random(1))
    quiz.record_answer(state, question, correct_positions(question)[0])
    return question, state


def test_a_quiz_cannot_start_with_no_questions_or_an_unknown_difficulty():
    with pytest.raises(AssertionError):
        quiz.new_quiz([], "easy")
    with pytest.raises(AssertionError):
        quiz.new_quiz(level_questions("easy"), "extreme")


def test_recording_an_answer_after_the_quiz_has_finished_is_a_bug():
    question, state = finished_one_question_quiz()
    with pytest.raises(AssertionError):
        quiz.record_answer(state, question, 0)


def test_asking_for_the_current_question_of_a_finished_quiz_is_a_bug():
    _, state = finished_one_question_quiz()
    with pytest.raises(AssertionError):
        quiz.current_question_id(state)


def test_recording_an_answer_to_the_wrong_question_or_position_is_a_bug():
    questions = level_questions("easy")[:2]
    state = quiz.new_quiz(questions, "easy", random.Random(1))
    current = quiz.find_question(questions, quiz.current_question_id(state))
    other = [q for q in questions if q["id"] != current["id"]][0]
    with pytest.raises(AssertionError):
        quiz.record_answer(state, other, 0)
    with pytest.raises(AssertionError):
        quiz.record_answer(state, current, 99)


def test_impossible_score_records_and_progress_values_are_bugs():
    with pytest.raises(AssertionError):
        quiz.make_score_record("Sam", "extreme", 1, 8, 10)
    with pytest.raises(AssertionError):
        quiz.make_score_record("Sam", "easy", 9, 8, 10)
    with pytest.raises(AssertionError):
        quiz.make_score_record("Sam", "easy", 1, 8, -1)
    with pytest.raises(AssertionError):
        quiz.percent_complete(9, 8)
    with pytest.raises(AssertionError):
        quiz.answer_rows(questions_by_id()["easy-1"], [0, 1, 2, 3], 7)


def current_question_id_in_session(client):
    state = quiz_state(client)
    return state["order"][len(state["results"])]


def test_bad_user_input_never_reaches_an_assertion(logged_in_client):
    """The routes check the user's input first, so even nonsense gets a friendly 400, not a crash."""
    logged_in_client.post("/quiz/start", data={"difficulty": "easy"})
    question_id = current_question_id_in_session(logged_in_client)
    for junk in ("", "abc", "-1", "99", "1e9"):
        response = logged_in_client.post("/quiz/answer", data={"question_id": question_id, "answer": junk})
        assert response.status_code == 400
    assert logged_in_client.post("/quiz/start", data={"difficulty": "extreme"}).status_code == 400
