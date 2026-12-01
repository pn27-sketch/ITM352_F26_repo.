# Requirements Satisfaction

This document shows how each requirement in the Web Application Assignment is met, where in the code, and which tests or checks prove it. Test names are `file::function`; run them all with `pytest`.

**Individual requirements:** 4 (Difficulty Levels) and 9 (Question Review and Explanation) are required. 7 (Interactive Visual Feedback) and 8 (Progress Bar) are done for extra credit.

---

## Functional requirements

### 1. User Interface
| Requirement | How it is met | Evidence |
|---|---|---|
| Clean, intuitive UI with HTML, CSS (JavaScript as needed) | Jinja templates in `templates/` share one layout (`base.html`) styled by `static/style.css`. No JavaScript was needed. | UAT checklist items 1-3 |
| Dynamic elements that respond to user actions: question display, answer options, submission feedback | Each answer submission produces a new page: the next question, or a feedback page with colour-coded answers, the explanation and the running score. | `test_quiz_flow.py::test_the_question_page_shows_the_stored_shuffled_answer_order`, `::test_wrong_answer_feedback_is_red_with_the_correct_answer_green_and_an_explanation`, `::test_correct_answer_feedback_is_green_only`, `::test_the_next_question_link_appears_until_the_last_one` |

### 2. Question Display
| Requirement | How it is met | Evidence |
|---|---|---|
| Questions loaded from a JSON file, not hard-coded | `data_store.load_questions()` reads `data/questions.json`; the pages contain no question text of their own. | `test_data_store.py::test_load_questions_reads_the_real_file`, `test_questions_file.py::test_there_are_24_questions_8_per_level` |
| Randomize question order and answer options each session | `quiz.new_quiz()` shuffles the questions and each question's answer positions (the same approach as Assignment 1's `rng.shuffle`). | `test_quiz.py::test_same_seed_gives_same_order`, `::test_different_seeds_give_different_question_order`, `::test_every_question_is_asked_exactly_once`, `::test_answer_orders_contain_every_answer_once_and_are_sometimes_shuffled`, `test_quiz_flow.py::test_two_quizzes_are_not_in_the_same_order` |

### 3. Answer Submission and Feedback
| Requirement | How it is met | Evidence |
|---|---|---|
| Real-time feedback on answer selections | `/quiz/answer` grades the choice and redirects to `/quiz/feedback`, which shows correct/incorrect, the right answer(s) and the explanation. | `test_quiz_flow.py::test_wrong_answer_feedback_is_red_with_the_correct_answer_green_and_an_explanation` |
| Score tracking updates on correct/incorrect answers | `quiz.record_answer()` adds points for correct answers only; the feedback page shows "Score so far". | `test_quiz.py::test_correct_answer_earns_the_level_points_and_wrong_earns_none`, `test_quiz_flow.py::test_points_follow_the_difficulty`, `::test_double_submitting_does_not_count_an_answer_twice` |
| Questions with more than one correct answer (carried over from Assignment 1) | Radio buttons submit the answer's original position; any correct position counts. | `test_quiz.py::test_either_correct_answer_counts_on_the_pick_one_questions`, `test_quiz_flow.py::test_either_correct_answer_is_accepted_and_the_other_is_shown` |

### 4. Data Management
| Requirement | How it is met | Evidence |
|---|---|---|
| Store questions, choices and user score data in JSON | `data/questions.json`, `data/users.json`, `data/scores.json`. | `test_data_store.py::test_users_round_trip`, `::test_add_score_appends_in_order` |
| Server-side Python handles storage and retrieval | All file access is in `data_store.py`; nothing else opens a data file. | `test_quiz_flow.py::test_a_finished_quiz_is_saved_once`, `::test_history_is_newest_first_and_private_to_each_user` |

### 5. Backend
| Requirement | How it is met | Evidence |
|---|---|---|
| Flask serves the application | `app.py` | The whole `tests/` suite drives the app through Flask's test client |
| RESTful APIs for retrieving questions and storing scores | `GET /api/questions` (optional `?difficulty=`), `GET /api/scores` (optional `?limit=`), `POST /api/scores`. JSON in and out, standard status codes (200, 201, 400, 401, 404, 405, 500), login required, correct answers never sent. See the README for the full reference. | `test_api.py` (16 tests), e.g. `::test_every_api_route_needs_a_login_and_answers_in_json`, `::test_questions_come_back_without_correct_flags_or_explanations`, `::test_posting_a_valid_score_saves_it_and_returns_201`, `::test_invalid_scores_are_rejected_with_messages_and_not_saved` |

### 6. Score Tracking and Feedback
| Requirement | How it is met | Evidence |
|---|---|---|
| Calculate and display the final score on completion | The results page shows points out of the maximum. | `test_quiz_flow.py::test_results_show_score_counts_time_and_topics` |
| Number correct/incorrect, time taken, areas for improvement | Results show correct and incorrect counts, time taken (`started_at` to `finished_at`), a weakest-first "Areas for improvement" list, and a score-by-topic table built from each question's `topic` tag. | `test_quiz_flow.py::test_results_show_score_counts_time_and_topics`, `::test_areas_for_improvement_name_the_topics_that_were_missed`, `::test_a_perfect_quiz_has_no_weak_topics_and_nothing_to_review`; `test_quiz.py::test_topic_summary_lists_the_weakest_topic_first`, `::test_format_duration` |

### 7. Error Handling and Validations
| Requirement | How it is met | Evidence |
|---|---|---|
| Input validation for text fields, login and registration | `validation.py` checks username (3-20 characters, letters/numbers/underscores) and password (8-128 characters, a letter and a number, matching confirmation). Login rejects empty fields and gives one generic message for a wrong password or unknown user. Quiz and API inputs are validated too (missing or out-of-range answers, bad API fields). | `test_validation.py` (11 tests), `test_accounts_routes.py::test_invalid_registration_shows_every_error_and_saves_nothing`, `::test_wrong_password_and_unknown_user_get_the_same_message`, `::test_empty_login_gets_a_friendly_message`, `test_quiz_flow.py::test_submitting_without_choosing_or_with_junk_is_refused_and_not_counted`, `test_api.py::test_invalid_scores_are_rejected_with_messages_and_not_saved` |
| User-friendly messages for validation failures and data-loading issues | Errors show in a highlighted box with plain-English text. A missing, damaged or badly formatted data file produces a friendly error page (or JSON error for the API), never a crash. If scores cannot be saved the user still sees their results. | `test_data_store.py` (missing/damaged/empty/bad-question tests), `test_accounts_routes.py::test_missing_question_file_shows_a_friendly_error_page`, `::test_damaged_question_file_shows_a_friendly_error_page`, `test_quiz_flow.py::test_corrupt_score_file_still_shows_results_with_a_warning`, `::test_question_removed_mid_quiz_clears_the_quiz`, `test_api.py::test_questions_report_a_missing_question_file_as_json` |
| Defensive programming (assertions) | `quiz.py` uses `assert` statements to catch mistakes in our own code: starting a quiz with no questions or an unknown difficulty, recording an answer after the quiz has finished or to the wrong question, an out-of-range answer position, and impossible scores or progress values. User input is validated by the routes first, so a user can never trigger an assertion; an `AssertionError` always means a bug to fix. | `test_quiz.py::test_a_quiz_cannot_start_with_no_questions_or_an_unknown_difficulty`, `::test_recording_an_answer_after_the_quiz_has_finished_is_a_bug`, `::test_asking_for_the_current_question_of_a_finished_quiz_is_a_bug`, `::test_recording_an_answer_to_the_wrong_question_or_position_is_a_bug`, `::test_impossible_score_records_and_progress_values_are_bugs`, `::test_bad_user_input_never_reaches_an_assertion` |
| Passwords are stored safely | Only a salted hash from `werkzeug.security` is stored. | `test_auth.py::test_register_stores_a_hash_not_the_password`, `test_accounts_routes.py::test_password_is_stored_hashed` |

---

## Non-functional requirements

### 8. User-Friendliness
| Feature | Where |
|---|---|
| Every form field has a visible label; hints under the fields explain the rules | `register.html`, `login.html` |
| Errors are announced to screen readers (`role="alert"`) | `_errors.html` |
| "Skip to content" link, visible keyboard focus outlines | `base.html`, `style.css` |
| Right and wrong answers are marked with words and ✓/✗, not colour alone | `_answer_rows.html`, `quiz.answer_rows()` |
| Progress bar has `role="progressbar"` and `aria-valuenow` | `_progress.html` |
| Animations are turned off for users who prefer reduced motion | `style.css` (`prefers-reduced-motion`) |
| Layout adapts to narrow screens (viewport tag, flexible grid, scrolling tables) | `base.html`, `style.css` |

Evidence: the UAT checklist below (keyboard-only use, phone-width layout and animations are judged by trying the app, so they are not covered by automated tests).

### 9. Documentation
`README.md` (setup, usage guide, API reference, design choices, limitations), this file, a header comment in every source file explaining its role and the AI use, and short explanatory comments in the code.

### 10. Performance
Pages are small, there is no JavaScript framework, and the JSON files are tiny. Measured with Flask's test client (no network, so real browsers will add transfer time): the home page, question page, quiz start and `/api/questions` each averaged about 1 ms per request over 300 requests. Questions are re-read from disk on each request, which keeps the code simple and picks up edits to `questions.json` immediately; with 24 questions the cost is negligible.

### 11. Quality Assurance
| Type | What |
|---|---|
| Unit tests | `test_validation.py`, `test_data_store.py`, `test_auth.py`, `test_quiz.py`, `test_questions_file.py` |
| Integration tests | `test_accounts_routes.py`, `test_quiz_flow.py`, `test_api.py` (drive the real routes through Flask's test client, using a temporary data folder) |
| User acceptance testing | The checklist below |

There are 121 test functions in `tests/`. Test results: ____ passed, ____ failed (fill in from `pytest` output).

### 12. Maintainability
- One job per file: routes (`app.py`), quiz rules (`quiz.py`), file access (`data_store.py`), accounts (`auth.py`), input rules (`validation.py`), API helpers (`api.py`).
- Quiz rules do not depend on Flask, so they are tested directly and can be reused.
- The data folder is a setting (`DATA_DIR`), so tests and deployments can point it elsewhere.
- One function builds the score record for both the website and the API (`quiz.make_score_record`).
- Repeated code is shared: loading the questions and turning a data problem into an error page (or API error) lives in `load_questions_or_error()` and `load_questions_or_api_error()` in `app.py`, not copied into each route.
- Descriptive names throughout; comments explain what a piece does for the application.

---

## Individual requirements

### 4. Difficulty Levels (required)
| Requirement | How it is met | Evidence |
|---|---|---|
| User selects Easy, Medium or Hard before starting | Home page has a Start button for each level showing its question count and points. | `test_accounts_routes.py::test_registering_logs_you_in_and_shows_the_home_page`, `test_quiz_flow.py::test_invalid_or_missing_difficulty_is_rejected` |
| Difficulty added to the questions | Every question in `questions.json` has a `difficulty` field. Medium is the Assignment 1 set; Easy has obviously wrong choices; Hard has close, tricky ones. | `test_questions_file.py::test_there_are_24_questions_8_per_level`, `::test_each_level_covers_the_same_topics_in_the_same_order` |
| Offer questions for the chosen level | Each level gives its own 8 questions. | `test_data_store.py::test_questions_for_difficulty_filters`, `test_quiz_flow.py::test_each_difficulty_gives_that_levels_8_questions` |
| Scoring adjusted per level | 1 / 2 / 3 points per correct answer (`quiz.POINTS_PER_LEVEL`). | `test_quiz.py::test_points_per_level_are_1_2_3`, `::test_correct_answer_earns_the_level_points_and_wrong_earns_none`, `test_quiz_flow.py::test_points_follow_the_difficulty` |

### 9. Question Review and Explanation (required)
| Requirement | How it is met | Evidence |
|---|---|---|
| Brief explanation after each question | Every question has an `explanation`, shown on the feedback page. | `test_questions_file.py::test_every_question_has_four_answers_a_topic_and_an_explanation`, `test_quiz_flow.py::test_wrong_answer_feedback_is_red_with_the_correct_answer_green_and_an_explanation` |
| End-of-quiz review screen for missed questions, with explanations | `/quiz/review` lists each missed question with the user's answer, the correct answer(s) and the explanation. If nothing was missed it says so. | `test_quiz_flow.py::test_review_lists_only_the_missed_questions_with_explanations`, `::test_a_perfect_quiz_has_no_weak_topics_and_nothing_to_review`, `::test_results_and_review_are_not_available_mid_quiz` |

### 7. Interactive Visual Feedback (extra credit)
Correct answers turn green and wrong picks turn red, with a pop or shake animation (CSS only), plus words and ✓/✗ so colour is not the only signal. Evidence: `test_quiz_flow.py::test_wrong_answer_feedback_is_red_with_the_correct_answer_green_and_an_explanation`, `::test_correct_answer_feedback_is_green_only`, `test_quiz.py::test_answer_rows_for_a_correct_pick_on_a_two_answer_question`, `::test_answer_rows_for_a_wrong_pick_show_the_correct_answers`. The colours and animations as rendered in a browser are checked by hand in UAT checklist items 7-9.

### 8. Progress Bar (extra credit)
A bar on the question and feedback pages fills as questions are answered (0%, 12%, 25% ... 100%) and animates between values. Evidence: `test_quiz_flow.py::test_progress_bar_fills_as_questions_are_answered`, `test_quiz.py::test_percent_complete_for_the_progress_bar`.

---

## User acceptance test checklist (to be completed by hand)

Acceptance testing means a person using the app. Run `python app.py`, open http://127.0.0.1:5000 in the browser you normally use, and record the result of each step. Browser and version used: ________  Date: ________

| # | Step | Expected | Result |
|---|---|---|---|
| 1 | Open the site while logged out | You land on the login page | |
| 2 | Register with a bad username/password (e.g. `a!`, `short`) | Clear error messages; no account created | |
| 3 | Register with valid details | You are logged in and see the three difficulty cards | |
| 4 | Log out, then log in with a wrong password | One generic "Incorrect username or password." message | |
| 5 | Log in correctly | Welcome page appears | |
| 6 | Start **Easy**; press Submit with nothing selected | Friendly "choose an answer" message; question stays | |
| 7 | Answer a question correctly | Green row, "Correct!", explanation, score +1 | |
| 8 | Answer one wrongly | Your pick shakes and turns red, correct answer green, explanation shown, labels in words | |
| 9 | Watch the progress bar | It fills after each answer, ending at 100% | |
| 10 | On a "pick one" question, choose either correct answer | Both are accepted | |
| 11 | Press the browser Back button after answering and submit again | The answer is not counted twice | |
| 12 | Finish the quiz | Results show points, correct/incorrect, time, topics, recent scores | |
| 13 | Press **Review missed questions** | Only missed questions, each with explanation | |
| 14 | Play Medium and Hard | Different questions; Medium = 2 pts, Hard = 3 pts per correct answer | |
| 15 | Play the same level twice | Question and answer order differ between plays | |
| 16 | Narrow the browser window to phone width | Layout stays readable; no sideways scrolling of the page | |
| 17 | Use only the keyboard (Tab, Space, Enter) through a whole question | Every control is reachable and shows a focus outline | |
| 18 | Temporarily rename `data/questions.json` and reload | Friendly error page; rename it back afterwards | |
