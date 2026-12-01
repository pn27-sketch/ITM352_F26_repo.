"""
quiz.py - the quiz rules, with no Flask in it.

This is the web version of the logic in your Assignment 1 quiz_game.py:
shuffle the questions, shuffle each question's answers, grade a choice, keep score.
Keeping it separate from app.py means it can be tested without a web server.

The "state" is a plain dictionary stored in the user's session cookie:
    difficulty      "easy" / "medium" / "hard"
    order           question ids in the shuffled order they will be asked
    answer_orders   {question id: shuffled list of answer positions}
    results         one entry per answered question
    started_at      time the quiz began (seconds)
    finished_at     time the last question was answered (set once, at the end)
Only ids and positions are stored (not question text) so the cookie stays small.

About the `assert` lines: they catch mistakes in OUR code (for example, recording an answer
after the quiz has finished). Mistakes by the USER (no answer chosen, a made-up answer number)
are checked by the routes in app.py before these functions run, so a user can never trigger an
assert. An AssertionError therefore always means "there is a bug to fix", not "bad input".

AI use: drafted with Claude (Anthropic). Prompt summary: "Convert my console
quiz_game.py shuffle-and-grade logic into functions that work on a state
dictionary, so a Flask app can keep the quiz progress in the session."
"""
import random
import time
from datetime import datetime, timezone

POINTS_PER_LEVEL = {"easy": 1, "medium": 2, "hard": 3}


def new_quiz(questions, difficulty, rng=random):
    """Start a quiz from the questions of one difficulty. rng can be swapped for tests."""
    assert difficulty in POINTS_PER_LEVEL, f"unknown difficulty: {difficulty}"
    assert questions, "a quiz needs at least one question"
    shuffled = questions.copy()
    rng.shuffle(shuffled)  # random question order, as in Assignment 1

    answer_orders = {}
    for question in shuffled:
        positions = list(range(len(question["answers"])))
        rng.shuffle(positions)  # random answer order for each question
        answer_orders[question["id"]] = positions

    return {
        "difficulty": difficulty,
        "order": [question["id"] for question in shuffled],
        "answer_orders": answer_orders,
        "results": [],
        "started_at": time.time(),
    }


def find_question(questions, question_id):
    """Look a question up by its id. Returns None if it is no longer in the file."""
    for question in questions:
        if question["id"] == question_id:
            return question
    return None


def is_finished(state):
    return len(state["results"]) >= len(state["order"])


def current_question_id(state):
    """The id of the question the user should answer next (quiz must not be finished)."""
    assert not is_finished(state), "there is no current question: the quiz is finished"
    return state["order"][len(state["results"])]


def shuffled_answers(question, state):
    """Answers in this quiz's shuffled order, as (original position, text) pairs.
    The radio button submits the original position, so grading does not depend on the shuffle."""
    positions = state["answer_orders"][question["id"]]
    return [(position, question["answers"][position]["text"]) for position in positions]


def parse_choice(raw_value, question):
    """Turn the submitted form value into a valid answer position, or None if it is not valid."""
    try:
        choice = int(raw_value)
    except (TypeError, ValueError):
        return None
    if 0 <= choice < len(question["answers"]):
        return choice
    return None


def record_answer(state, question, chosen_position):
    """Grade the choice, add it to the results and return that result.
    Some questions have more than one correct answer; picking any one of them is correct."""
    # current_question_id() also asserts the quiz is not already finished.
    assert question["id"] == current_question_id(state), "answered a question that is not the current one"
    assert 0 <= chosen_position < len(question["answers"]), "answer position is out of range"
    correct = question["answers"][chosen_position]["correct"]
    result = {
        "id": question["id"],
        "chosen": chosen_position,
        "correct": correct,
        "points": POINTS_PER_LEVEL[state["difficulty"]] if correct else 0,
    }
    state["results"].append(result)
    if is_finished(state):
        state["finished_at"] = time.time()
    return result


def total_points(state):
    return sum(result["points"] for result in state["results"])


def correct_count(state):
    return sum(1 for result in state["results"] if result["correct"])


def max_points(state):
    return len(state["order"]) * POINTS_PER_LEVEL[state["difficulty"]]


# ---------------------------------------------------------------- feedback and review

def percent_complete(done, total):
    """Whole-number percentage for the progress bar (rounded down, so 100 means truly finished)."""
    assert 0 <= done <= total, "cannot have answered more questions than the quiz contains"
    return 100 * done // total if total else 0


def answer_rows(question, positions, chosen):
    """Describe every answer for the feedback and review pages, in the order the user saw them.

    status is "correct", "wrong" or "neutral" and drives the green/red styling.
    label repeats the meaning in words so the page never relies on colour alone.
    """
    assert 0 <= chosen < len(question["answers"]), "chosen answer position is out of range"
    answered_correctly = question["answers"][chosen]["correct"]
    rows = []
    for position in positions:
        answer = question["answers"][position]
        picked = position == chosen
        if picked and answer["correct"]:
            status, label = "correct", "Your answer: correct"
        elif picked:
            status, label = "wrong", "Your answer: incorrect"
        elif answer["correct"]:
            status = "correct"
            label = "Also correct" if answered_correctly else "Correct answer"
        else:
            status, label = "neutral", ""
        rows.append({"text": answer["text"], "status": status, "label": label, "picked": picked})
    return rows


# ---------------------------------------------------------------- results

def _weakest_first(row):
    """Sort key: lowest percentage first, then topic name."""
    return (row["percent"], row["topic"])


def topic_summary(pairs):
    """Correct/total per topic. pairs is a list of (result, question) tuples.
    Returned weakest topic first, which is the order "areas for improvement" needs."""
    by_topic = {}
    for result, question in pairs:
        row = by_topic.setdefault(
            question["topic"], {"topic": question["topic"], "correct": 0, "total": 0}
        )
        row["total"] += 1
        if result["correct"]:
            row["correct"] += 1
    rows = list(by_topic.values())
    for row in rows:
        row["percent"] = round(100 * row["correct"] / row["total"])
    return sorted(rows, key=_weakest_first)


def time_taken(state):
    """Whole seconds from the first question being shown to the last answer being submitted."""
    end = state.get("finished_at", time.time())
    return max(0, int(end - state["started_at"]))


def format_duration(seconds):
    """49 -> '49 sec', 83 -> '1 min 23 sec'."""
    minutes, secs = divmod(seconds, 60)
    return f"{minutes} min {secs} sec" if minutes else f"{secs} sec"


def make_score_record(username, difficulty, correct, total, seconds):
    """The dictionary saved to scores.json. Used by both the web quiz and the API,
    so the two always store the same shape. Points are worked out here, never trusted."""
    assert difficulty in POINTS_PER_LEVEL, f"unknown difficulty: {difficulty}"
    assert 0 <= correct <= total, "correct answers cannot exceed the number of questions"
    assert seconds >= 0, "a quiz cannot take negative time"
    points = POINTS_PER_LEVEL[difficulty]
    return {
        "username": username,
        "difficulty": difficulty,
        "score": correct * points,
        "max_score": total * points,
        "correct": correct,
        "total": total,
        "seconds": seconds,
        "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def build_score_record(username, state):
    """The score record for a finished web quiz."""
    return make_score_record(
        username, state["difficulty"], correct_count(state), len(state["order"]), time_taken(state)
    )
