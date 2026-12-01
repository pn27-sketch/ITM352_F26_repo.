# NFL Rushing Quiz - Flask Web App

A web version of the Assignment 1 console quiz. Log in, pick **Easy**, **Medium** or **Hard**, answer 8 questions about NFL rushing records, and get instant feedback with an explanation after every answer. At the end you see your score, time, weakest topics, and a review of the questions you missed.

The Medium questions are the Assignment 1 questions. Easy and Hard cover the same 8 topics with obviously-wrong and tricky answer choices.

## Features

- **Accounts:** register and log in with a password (stored hashed, never as plain text).
- **Difficulty levels (individual requirement 4):** Easy = 1 point per question, Medium = 2, Hard = 3. Each level has its own 8 questions.
- **Explanations and review (individual requirement 9):** every answer shows an explanation, and a review screen lists the questions you missed.
- **Green/red feedback (extra credit, requirement 7)** and a **progress bar (extra credit, requirement 8)**.
- **Randomized:** question order and answer order are shuffled every quiz.
- **Multiple correct answers:** the "pick one" questions accept either right answer, as in Assignment 1.
- **Results:** points, correct/incorrect counts, time taken, areas for improvement by topic, and your last 5 scores.
- **JSON API** for questions and scores (login required).

## Setup

Developed on Python 3.12 with Flask 3.1.

```bash
cd quiz_app
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000, click **Create an account**, and you are in.

Optional: set a real secret key for the session cookie (`export SECRET_KEY="some long random text"`). Without it the app uses a development-only default.

## Running the tests

```bash
pytest
```

The tests use a temporary copy of the data folder, so they never touch your real accounts or scores.

## How to use it

1. **Register** with a username (3-20 letters, numbers or underscores) and a password (8+ characters with a letter and a number). Registering logs you in.
2. On the home page, press **Start Easy / Medium / Hard**.
3. Pick one answer and press **Submit answer**. You will see green/red feedback, the correct answer, an explanation and your score so far, then **Next question**.
4. After question 8, **See my results** shows your score, time, topic breakdown and recent scores.
5. Press **Review missed questions** to go back over what you got wrong. **Play again** returns to the home page.
6. **Log out** is in the top-right corner.

## Project layout

| File / folder | What it does |
|---|---|
| `app.py` | Flask routes only: accounts, the quiz pages and the API |
| `quiz.py` | The quiz rules with no Flask in them: shuffling, grading, scoring, topic summary. The web version of Assignment 1's `quiz_game.py` |
| `data_store.py` | The only code that reads or writes JSON files; turns file problems into friendly errors |
| `auth.py` | Creating accounts and checking logins (password hashing) |
| `validation.py` | Username and password rules |
| `api.py` | API helpers: hides correct answers, validates submitted scores |
| `templates/` | Jinja HTML pages (`base.html` is the shared layout) |
| `static/style.css` | All styling (plain CSS) |
| `data/questions.json` | The 24 questions (read only) |
| `data/users.json`, `data/scores.json` | Created automatically at run time |
| `tests/` | pytest tests |

## Data files

`questions.json` is a list of questions, each shaped like this:

```json
{
  "id": "medium-1",
  "difficulty": "medium",
  "topic": "Career Records",
  "question": "Who holds the NFL career rushing yards record, with 18,355 yards?",
  "answers": [{"text": "Emmitt Smith", "correct": true}, {"text": "Walter Payton", "correct": false}],
  "explanation": "..."
}
```

`users.json` maps a lowercase username to `{"username", "password_hash"}`. `scores.json` is a list of finished-quiz records (`username`, `difficulty`, `score`, `max_score`, `correct`, `total`, `seconds`, `completed_at`).

## JSON API

All API routes need you to be logged in (they use the same session cookie as the website). Errors always look like `{"errors": ["..."]}`.

| Method and address | What it does |
|---|---|
| `GET /api/questions` | All questions. Add `?difficulty=easy`, `medium` or `hard` to filter. The `correct` flags and explanations are **not** included. |
| `GET /api/scores` | Your saved scores, newest first. `?limit=N` (1-100, default 10). |
| `POST /api/scores` | Save a score. Body: `{"difficulty": "medium", "correct": 5, "total": 8, "seconds": 90}`. Returns `201` and the saved record. |

Status codes: `200` OK, `201` created, `400` bad input, `401` not logged in, `404`/`405` unknown address or method, `500` a data file problem.

```bash
curl -c cookies.txt -d "username=Sam_1&password=gridiron22&confirm=gridiron22" http://127.0.0.1:5000/register
curl -b cookies.txt "http://127.0.0.1:5000/api/questions?difficulty=easy"
curl -b cookies.txt -H "Content-Type: application/json" \
     -d '{"difficulty":"medium","correct":5,"total":8,"seconds":90}' http://127.0.0.1:5000/api/scores
curl -b cookies.txt "http://127.0.0.1:5000/api/scores?limit=5"
```

## Design choices

- **JSON files, not a database.** The assignment allows it, the files are easy to read and edit, and it matches Assignment 1. The cost is listed under limitations.
- **Quiz progress lives in the session cookie, as IDs only.** The cookie stores the shuffled order of question IDs, the shuffled answer positions and your results, not the question text. That keeps it far below the browsers' 4 KB cookie limit (a test checks this).
- **Grading uses each answer's original position.** The radio buttons submit the position in `questions.json`, so shuffling the display can never affect grading.
- **Each answer form carries the question's ID.** The server ignores a submission for any other question, so double-clicks, the back button and old tabs cannot count an answer twice.
- **The server works out points.** The browser never sends a score for the website quiz, and the API recomputes points from `correct` and the difficulty.
- **The API never reveals the answers.** Correct flags and explanations stay on the server.
- **Quiz rules are separate from Flask** (`quiz.py`), so they are easy to test and to change.
- **Plain HTML and CSS, no JavaScript.** Feedback colours, animations and the progress bar are all CSS. Animations switch off for people whose devices ask for reduced motion, and answers are also labelled in words, not just colour.
- **Assertions guard against our own bugs.** `quiz.py` uses `assert` statements for things that can only go wrong if the code is misused (for example, recording an answer after the quiz has ended). The routes validate user input first, so a user can never trigger one. If you run Python with `-O`, assertions are switched off, so they are a development aid and not a substitute for validation.
- **Failures never lose the user's result.** If `scores.json` cannot be read or written, the results page still shows with a note.

## Changes from Assignment 1

Two facts in the Assignment 1 questions were wrong and were fixed in the Medium set:

- The "2,000 yards in a season" question said two running backs had done it. Nine have, so it now asks "Which of these running backs has rushed for over 2,000 yards in a single season?" (Barry Sanders and Terrell Davis are still correct).
- The 2020 rushing leader, Derrick Henry, ran for 2,027 yards, not 1,540.

## Known limitations

- **No CSRF protection.** The forms do not include CSRF tokens (Flask-WTF or hand-written tokens would add them). This was a deliberate scope decision for a class project; a real deployment should add it.
- **No file locking.** If two people finish a quiz at exactly the same moment, one saved score could overwrite the other. A database would fix this.
- **Development server only.** `python app.py` is for development; it is not set up for production.
- **Time taken** runs from the first question being shown to the last answer being submitted, so it includes time spent reading feedback pages.
- **API scores are self-reported.** `POST /api/scores` checks that a score is possible (valid level, right question count, correct between 0 and total) but cannot prove the quiz was played.
- **No password reset or login rate limiting.**
- **Default secret key.** Set `SECRET_KEY` before putting this anywhere public.

## Use of AI

AI (Claude) was used to help build this project. Every Python file, test file, template and the stylesheet starts with a comment saying it was AI-assisted and summarising the prompt. `data/questions.json` cannot hold comments, so note here that the Medium questions are from Assignment 1 (two facts corrected), while the Easy and Hard questions and all explanations were written with AI. The full account is in the separate AI usage document.
