"""
app.py - the Flask routes (what happens when a browser visits each URL).

Only routing lives here. File access is in data_store.py, input rules are in
validation.py, accounts are in auth.py and the quiz rules are in quiz.py,
so each file has one job.

AI use: drafted with Claude (Anthropic). Prompt summary: "Write Flask routes
for register, login, logout and a quiz that keeps its progress in the session:
choose a difficulty, answer one question per page, see colour-coded feedback
with an explanation and a progress bar, then see results (score, time, topics),
review missed questions, and save the score to a JSON file. Also JSON API routes
for questions and scores (login required; correct answers are never sent)."
"""
import os

from flask import Flask, jsonify, redirect, render_template, request, session, url_for

import api
import auth
import data_store
import quiz
import validation

app = Flask(__name__)

# DATA_DIR is a setting (not a hard-coded path) so tests can point it at a temp folder.
app.config["DATA_DIR"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

# Flask signs the session cookie with this key so it cannot be edited by the user.
# Set a real random SECRET_KEY environment variable before deploying anywhere.
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-secret-change-me")

QUIZ_LOST_MESSAGE = "Your quiz could not be continued. Please start a new one."


# ---------------------------------------------------------------- helpers

def logged_in_user():
    """The username stored in the session, or None if nobody is logged in."""
    return session.get("username")


def start_session(username):
    """Log someone in by saving their name in the session cookie."""
    session.clear()  # drop any old session data first
    session["username"] = username


def data_error_page(error):
    """Friendly page for a missing or damaged data file."""
    return render_template("error.html", message=str(error)), 500


def load_questions_or_error():
    """Load the question bank for a web page.
    Returns (questions, None) on success, or (None, error_page_response) if the file is
    missing or damaged. The caller returns the error page straight away."""
    try:
        return data_store.load_questions(app.config["DATA_DIR"]), None
    except data_store.DataLoadError as error:
        return None, data_error_page(error)


def quiz_lost_page():
    """The question file changed while a quiz was running, so the quiz cannot go on."""
    session.pop("quiz", None)
    return data_error_page(QUIZ_LOST_MESSAGE)


def result_pairs(state, questions):
    """Match each answered question's result with its question text.
    Returns None if a question has disappeared from the question file."""
    pairs = []
    for result in state["results"]:
        question = quiz.find_question(questions, result["id"])
        if question is None:
            return None
        pairs.append((result, question))
    return pairs


def save_finished_quiz(state):
    """Store the finished quiz's score. Returns False if it could not be saved,
    so the user still sees their results instead of an error page."""
    record = quiz.build_score_record(logged_in_user(), state)
    try:
        data_store.add_score(app.config["DATA_DIR"], record)
    except (data_store.DataLoadError, data_store.DataSaveError):
        return False
    return True


def render_home(errors=(), status=200):
    """The home page with the three difficulty levels and their question counts."""
    questions, error_page = load_questions_or_error()
    if error_page:
        return error_page
    levels = [
        {
            "name": level,
            "count": len(data_store.questions_for_difficulty(questions, level)),
            "points": points,
        }
        for level, points in quiz.POINTS_PER_LEVEL.items()
    ]
    return render_template(
        "home.html", username=logged_in_user(), levels=levels, errors=errors
    ), status


def show_question(state, errors=(), status=200):
    """Show the quiz question the user should answer next."""
    questions, error_page = load_questions_or_error()
    if error_page:
        return error_page
    question = quiz.find_question(questions, quiz.current_question_id(state))
    if question is None:
        return quiz_lost_page()
    answered = len(state["results"])
    total = len(state["order"])
    return render_template(
        "question.html",
        question=question,
        answers=quiz.shuffled_answers(question, state),
        number=answered + 1,
        total=total,
        difficulty=state["difficulty"],
        percent_from=quiz.percent_complete(answered, total),
        percent_to=quiz.percent_complete(answered, total),
        errors=errors,
    ), status


# ---------------------------------------------------------------- accounts

@app.route("/")
def index():
    """Home page: welcome the user and let them pick a difficulty."""
    if not logged_in_user():
        return redirect(url_for("login"))
    return render_home()


@app.route("/register", methods=["GET", "POST"])
def register():
    """Show the sign-up form (GET) or create the account (POST)."""
    if request.method == "GET":
        return render_template("register.html", errors=[], username="")

    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    confirm = request.form.get("confirm", "")

    errors = validation.validate_registration(username, password, confirm)
    if not errors:
        try:
            taken_message = auth.register_user(app.config["DATA_DIR"], username, password)
        except (data_store.DataLoadError, data_store.DataSaveError) as error:
            return data_error_page(error)
        if taken_message:
            errors.append(taken_message)
    if errors:
        # Re-show the form with the username filled in, but never the password.
        return render_template("register.html", errors=errors, username=username), 400

    start_session(username)
    return redirect(url_for("index"))


@app.route("/login", methods=["GET", "POST"])
def login():
    """Show the login form (GET) or check the credentials (POST)."""
    if request.method == "GET":
        return render_template("login.html", errors=[], username="")

    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    if not username or not password:
        return render_template(
            "login.html", errors=["Please enter your username and password."], username=username
        ), 400

    try:
        display_name = auth.authenticate(app.config["DATA_DIR"], username, password)
    except data_store.DataLoadError as error:
        return data_error_page(error)
    if display_name is None:
        return render_template("login.html", errors=[auth.LOGIN_ERROR], username=username), 401

    start_session(display_name)
    return redirect(url_for("index"))


@app.route("/logout", methods=["POST"])
def logout():
    """Log out by clearing the session. POST-only so a stray link cannot log you out."""
    session.clear()
    return redirect(url_for("login"))


# ---------------------------------------------------------------- the quiz

@app.route("/quiz/start", methods=["POST"])
def quiz_start():
    """Begin a new quiz at the chosen difficulty."""
    if not logged_in_user():
        return redirect(url_for("login"))

    difficulty = request.form.get("difficulty", "")
    if difficulty not in quiz.POINTS_PER_LEVEL:
        return render_home(["Please choose Easy, Medium or Hard."], 400)

    questions, error_page = load_questions_or_error()
    if error_page:
        return error_page
    level_questions = data_store.questions_for_difficulty(questions, difficulty)
    if not level_questions:
        return data_error_page(f"There are no {difficulty} questions available right now.")

    session["quiz"] = quiz.new_quiz(level_questions, difficulty)
    return redirect(url_for("quiz_question"))


@app.route("/quiz")
def quiz_question():
    """Show the next unanswered question, or go to the results if there are none left."""
    if not logged_in_user():
        return redirect(url_for("login"))
    state = session.get("quiz")
    if state is None:
        return redirect(url_for("index"))
    if quiz.is_finished(state):
        return redirect(url_for("quiz_results"))
    return show_question(state)


@app.route("/quiz/answer", methods=["POST"])
def quiz_answer():
    """Grade the submitted answer, then send the user to the feedback page."""
    if not logged_in_user():
        return redirect(url_for("login"))
    state = session.get("quiz")
    if state is None or quiz.is_finished(state):
        return redirect(url_for("quiz_question"))

    # The form carries the id of the question it was showing. If it is not the one
    # we expect (back button, double click, old tab), ignore it instead of
    # counting an answer twice.
    if request.form.get("question_id") != quiz.current_question_id(state):
        return redirect(url_for("quiz_question"))

    questions, error_page = load_questions_or_error()
    if error_page:
        return error_page
    question = quiz.find_question(questions, quiz.current_question_id(state))
    if question is None:
        return quiz_lost_page()

    chosen = quiz.parse_choice(request.form.get("answer"), question)
    if chosen is None:
        return show_question(state, ["Please choose an answer before submitting."], 400)

    quiz.record_answer(state, question, chosen)
    if quiz.is_finished(state):
        # Runs exactly once per quiz, because answers after the end are ignored above.
        state["saved"] = save_finished_quiz(state)
    # Changes inside a nested dictionary are not noticed by Flask, so assign the
    # state back to the session to make sure the updated cookie is sent.
    session["quiz"] = state
    return redirect(url_for("quiz_feedback"))


@app.route("/quiz/feedback")
def quiz_feedback():
    """Show whether the last answer was right, with green/red answers and the explanation."""
    if not logged_in_user():
        return redirect(url_for("login"))
    state = session.get("quiz")
    if state is None or not state["results"]:
        return redirect(url_for("quiz_question"))

    questions, error_page = load_questions_or_error()
    if error_page:
        return error_page
    last = state["results"][-1]
    question = quiz.find_question(questions, last["id"])
    if question is None:
        return quiz_lost_page()

    answered = len(state["results"])
    total = len(state["order"])
    return render_template(
        "feedback.html",
        question=question,
        rows=quiz.answer_rows(question, state["answer_orders"][question["id"]], last["chosen"]),
        correct=last["correct"],
        points=last["points"],
        score=quiz.total_points(state),
        number=answered,
        total=total,
        percent_from=quiz.percent_complete(answered - 1, total),
        percent_to=quiz.percent_complete(answered, total),
        finished=quiz.is_finished(state),
    )


@app.route("/quiz/results")
def quiz_results():
    """Final results: score, counts, time taken, topic breakdown and recent scores."""
    if not logged_in_user():
        return redirect(url_for("login"))
    state = session.get("quiz")
    if state is None or not quiz.is_finished(state):
        return redirect(url_for("quiz_question"))

    questions, error_page = load_questions_or_error()
    if error_page:
        return error_page
    pairs = result_pairs(state, questions)
    if pairs is None:
        return quiz_lost_page()

    topics = quiz.topic_summary(pairs)

    # The score history is a nice extra; if it cannot be read, still show the results.
    try:
        history = data_store.recent_scores(
            data_store.load_scores(app.config["DATA_DIR"]), logged_in_user()
        )
        recent = [
            {
                "date": record["completed_at"][:10],
                "difficulty": record["difficulty"].capitalize(),
                "score": f"{record['score']} / {record['max_score']}",
                "time": quiz.format_duration(record["seconds"]),
            }
            for record in history
        ]
    except (data_store.DataLoadError, KeyError):
        recent = None

    total = len(state["order"])
    correct = quiz.correct_count(state)
    return render_template(
        "results.html",
        difficulty=state["difficulty"],
        score=quiz.total_points(state),
        max_score=quiz.max_points(state),
        correct=correct,
        incorrect=total - correct,
        total=total,
        time_text=quiz.format_duration(quiz.time_taken(state)),
        topics=topics,
        weak_topics=[topic for topic in topics if topic["correct"] < topic["total"]],
        recent=recent,
        saved=state.get("saved", False),
    )


@app.route("/quiz/review")
def quiz_review():
    """Review screen: every missed question with the user's answer, the right answer and the explanation."""
    if not logged_in_user():
        return redirect(url_for("login"))
    state = session.get("quiz")
    if state is None or not quiz.is_finished(state):
        return redirect(url_for("quiz_question"))

    questions, error_page = load_questions_or_error()
    if error_page:
        return error_page
    pairs = result_pairs(state, questions)
    if pairs is None:
        return quiz_lost_page()

    missed = []
    for number, (result, question) in enumerate(pairs, start=1):
        if not result["correct"]:
            missed.append(
                {
                    "number": number,
                    "question": question,
                    "rows": quiz.answer_rows(
                        question, state["answer_orders"][question["id"]], result["chosen"]
                    ),
                }
            )
    return render_template(
        "review.html", missed=missed, total=len(state["order"]), difficulty=state["difficulty"]
    )


# ---------------------------------------------------------------- JSON API
# These routes return JSON instead of web pages (core requirement 5). They use the same
# login session as the website and always report problems as {"errors": [...]}.

def api_errors(messages, status):
    """A JSON error response."""
    return jsonify({"errors": list(messages)}), status


def load_questions_or_api_error():
    """Same as load_questions_or_error(), but the error is a JSON response for the API."""
    try:
        return data_store.load_questions(app.config["DATA_DIR"]), None
    except data_store.DataLoadError as error:
        return None, api_errors([str(error)], 500)


@app.route("/api/questions")
def api_questions():
    """GET /api/questions[?difficulty=easy|medium|hard]. Questions without answers' correct flags."""
    if not logged_in_user():
        return api_errors(["Login required."], 401)
    questions, error_response = load_questions_or_api_error()
    if error_response:
        return error_response

    difficulty = request.args.get("difficulty")
    if difficulty is not None:
        if difficulty not in quiz.POINTS_PER_LEVEL:
            return api_errors(["difficulty must be one of: easy, medium, hard."], 400)
        questions = data_store.questions_for_difficulty(questions, difficulty)

    public = [api.public_question(question) for question in questions]
    return jsonify({"count": len(public), "questions": public})


@app.route("/api/scores", methods=["GET"])
def api_scores_list():
    """GET /api/scores[?limit=N]. The logged-in user's saved scores, newest first."""
    if not logged_in_user():
        return api_errors(["Login required."], 401)

    try:
        limit = int(request.args.get("limit", 10))
    except ValueError:
        limit = 0
    if not 1 <= limit <= 100:
        return api_errors(["limit must be a whole number from 1 to 100."], 400)

    try:
        scores = data_store.load_scores(app.config["DATA_DIR"])
    except data_store.DataLoadError as error:
        return api_errors([str(error)], 500)
    mine = data_store.recent_scores(scores, logged_in_user(), limit)
    return jsonify({"username": logged_in_user(), "count": len(mine), "scores": mine})


@app.route("/api/scores", methods=["POST"])
def api_scores_add():
    """POST /api/scores with JSON {difficulty, correct, total, seconds}. Saves a score for the logged-in user."""
    if not logged_in_user():
        return api_errors(["Login required."], 401)

    payload = request.get_json(silent=True)  # None if the body is missing or not valid JSON
    if payload is None:
        return api_errors(["The request body must be valid JSON."], 400)

    questions, error_response = load_questions_or_api_error()
    if error_response:
        return error_response
    question_counts = {
        level: len(data_store.questions_for_difficulty(questions, level))
        for level in quiz.POINTS_PER_LEVEL
    }

    values, errors = api.validate_score_submission(payload, question_counts)
    if errors:
        return api_errors(errors, 400)

    # The username always comes from the session, never from the request body.
    record = quiz.make_score_record(
        logged_in_user(), values["difficulty"], values["correct"], values["total"], values["seconds"]
    )
    try:
        data_store.add_score(app.config["DATA_DIR"], record)
    except (data_store.DataLoadError, data_store.DataSaveError) as error:
        return api_errors([str(error)], 500)
    return jsonify({"score": record}), 201


# ---------------------------------------------------------------- error pages

@app.errorhandler(404)
def page_not_found(_error):
    """Friendly page for URLs that do not exist (JSON for /api/ URLs)."""
    if request.path.startswith("/api/"):
        return api_errors(["That API address does not exist."], 404)
    return render_template("error.html", message="That page could not be found."), 404


@app.errorhandler(405)
def method_not_allowed(_error):
    """Friendly message when a URL is used with the wrong method (JSON for /api/ URLs)."""
    if request.path.startswith("/api/"):
        return api_errors(["That method is not allowed for this API address."], 405)
    return render_template("error.html", message="That action is not allowed here."), 405


if __name__ == "__main__":
    app.run(debug=True)
