"""Checks on the real data/questions.json (core requirement 2; individual requirements 4 and 9).

AI use: drafted with Claude (Anthropic). Prompt summary: "Write pytest data-integrity checks for the 24-question JSON file (8 per difficulty)."
"""
from helpers import correct_positions, load_real_questions, questions_by_id

LEVELS = ("easy", "medium", "hard")


def test_there_are_24_questions_8_per_level():
    questions = load_real_questions()
    assert len(questions) == 24
    for level in LEVELS:
        assert sum(1 for q in questions if q["difficulty"] == level) == 8


def test_ids_are_unique_and_match_their_level():
    questions = load_real_questions()
    assert len({q["id"] for q in questions}) == 24
    assert all(q["id"].startswith(q["difficulty"] + "-") for q in questions)


def test_every_question_has_four_answers_a_topic_and_an_explanation():
    for question in load_real_questions():
        assert len(question["answers"]) == 4, question["id"]
        assert question["topic"].strip(), question["id"]
        assert len(question["explanation"].strip()) > 20, question["id"]


def test_each_level_covers_the_same_topics_in_the_same_order():
    by_id = questions_by_id()
    for number in range(1, 9):
        topics = {by_id[f"{level}-{number}"]["topic"] for level in LEVELS}
        assert len(topics) == 1, number


def test_only_the_pick_one_questions_have_two_correct_answers():
    for question in load_real_questions():
        expected = 2 if question["id"].endswith("-5") else 1
        assert len(correct_positions(question)) == expected, question["id"]


def test_answers_within_a_question_are_different():
    for question in load_real_questions():
        texts = [answer["text"] for answer in question["answers"]]
        assert len(set(texts)) == len(texts), question["id"]


def test_the_two_corrected_assignment_1_facts_stay_fixed():
    by_id = questions_by_id()
    assert "2,027" in by_id["medium-8"]["question"]
    assert "Two running backs" not in by_id["medium-5"]["question"]
