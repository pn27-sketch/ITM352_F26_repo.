"""Unit tests for data_store.py - loading and saving the JSON files (core requirements 4 and 7).

AI use: drafted with Claude (Anthropic). Prompt summary: "Write pytest tests for a JSON data-loading module, including missing, damaged and unwritable files."
"""
import json
import os

import pytest

import data_store


def write(data_dir, name, content):
    with open(os.path.join(data_dir, name), "w", encoding="utf-8") as file:
        file.write(content)


def good_question(**changes):
    question = {
        "id": "x-1", "difficulty": "easy", "topic": "T", "question": "Q?", "explanation": "E",
        "answers": [{"text": "a", "correct": True}, {"text": "b", "correct": False}],
    }
    question.update(changes)
    return question


# ---- questions
def test_load_questions_reads_the_real_file(data_dir):
    assert len(data_store.load_questions(data_dir)) == 24


def test_missing_question_file_gives_friendly_error(tmp_path):
    with pytest.raises(data_store.DataLoadError) as problem:
        data_store.load_questions(str(tmp_path))
    assert "could not be found" in str(problem.value)


def test_damaged_question_file_gives_friendly_error(tmp_path):
    write(str(tmp_path), "questions.json", "{not json")
    with pytest.raises(data_store.DataLoadError) as problem:
        data_store.load_questions(str(tmp_path))
    assert "damaged" in str(problem.value)


def test_empty_question_list_is_rejected(tmp_path):
    write(str(tmp_path), "questions.json", "[]")
    with pytest.raises(data_store.DataLoadError):
        data_store.load_questions(str(tmp_path))


def test_question_missing_a_field_is_rejected(tmp_path):
    broken = good_question()
    del broken["explanation"]
    write(str(tmp_path), "questions.json", json.dumps([broken]))
    with pytest.raises(data_store.DataLoadError) as problem:
        data_store.load_questions(str(tmp_path))
    assert "missing information" in str(problem.value)


def test_unknown_difficulty_is_rejected(tmp_path):
    write(str(tmp_path), "questions.json", json.dumps([good_question(difficulty="extreme")]))
    with pytest.raises(data_store.DataLoadError):
        data_store.load_questions(str(tmp_path))


def test_question_without_a_correct_answer_is_rejected(tmp_path):
    answers = [{"text": "a", "correct": False}, {"text": "b", "correct": False}]
    write(str(tmp_path), "questions.json", json.dumps([good_question(answers=answers)]))
    with pytest.raises(data_store.DataLoadError) as problem:
        data_store.load_questions(str(tmp_path))
    assert "no correct answer" in str(problem.value)


def test_question_with_one_answer_is_rejected(tmp_path):
    answers = [{"text": "a", "correct": True}]
    write(str(tmp_path), "questions.json", json.dumps([good_question(answers=answers)]))
    with pytest.raises(data_store.DataLoadError):
        data_store.load_questions(str(tmp_path))


def test_questions_for_difficulty_filters(data_dir):
    questions = data_store.load_questions(data_dir)
    for level in ("easy", "medium", "hard"):
        chosen = data_store.questions_for_difficulty(questions, level)
        assert len(chosen) == 8
        assert all(question["difficulty"] == level for question in chosen)


# ---- users
def test_no_users_file_means_no_users(tmp_path):
    assert data_store.load_users(str(tmp_path)) == {}


def test_users_round_trip(tmp_path):
    data_store.save_users(str(tmp_path), {"sam": {"username": "Sam"}})
    assert data_store.load_users(str(tmp_path)) == {"sam": {"username": "Sam"}}


def test_damaged_users_file_gives_friendly_error(tmp_path):
    write(str(tmp_path), "users.json", "oops")
    with pytest.raises(data_store.DataLoadError):
        data_store.load_users(str(tmp_path))


def test_unwritable_users_file_gives_save_error(tmp_path):
    os.mkdir(os.path.join(str(tmp_path), "users.json"))  # a folder where the file should be
    with pytest.raises(data_store.DataSaveError):
        data_store.save_users(str(tmp_path), {})


# ---- scores
def test_no_scores_file_means_no_scores(tmp_path):
    assert data_store.load_scores(str(tmp_path)) == []


def test_add_score_appends_in_order(tmp_path):
    data_store.add_score(str(tmp_path), {"username": "Sam", "n": 1})
    data_store.add_score(str(tmp_path), {"username": "Sam", "n": 2})
    assert [record["n"] for record in data_store.load_scores(str(tmp_path))] == [1, 2]


def test_scores_file_must_be_a_list(tmp_path):
    write(str(tmp_path), "scores.json", "{}")
    with pytest.raises(data_store.DataLoadError):
        data_store.load_scores(str(tmp_path))


def test_recent_scores_newest_first_limited_and_per_user():
    scores = [{"username": "Sam", "n": i} for i in range(7)] + [{"username": "Pat", "n": 99}]
    recent = data_store.recent_scores(scores, "sam", limit=5)
    assert [record["n"] for record in recent] == [6, 5, 4, 3, 2]
