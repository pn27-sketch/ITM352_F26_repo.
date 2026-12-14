# 1. Summary

Claude (Anthropic's AI assistant, used in the claude.ai chat) **generated essentially all of the code, tests and documents** in this project, working from my requests over about 20 prompts plus several "Continue" replies. That is roughly 2,300 lines of Python, 800 lines of templates, CSS and JavaScript, 1,900 lines of tests and about 7,800 words of documentation.

My part was deciding what to build and what to change, supplying the instructor's feedback, the assignment and the grading rubric, creating the real data account and key, running the application and the live data sync on my own computer, revoking a key I had exposed, and checking the results. I am responsible for the project and for being able to explain it. This file says exactly where AI was used so it can be graded fairly.

# 2. Tools used

| Tool | Used for |
|---|---|
| Claude Sonnet 5.5 in the claude.ai chat, with code execution, file creation and web search | Planning, all code, tests and documents, bug finding, competitor and map-pool research, screenshots for checking the design |
| Claude Docs (inside claude.ai) | Editable documents: the first proposal and requirements, the checkpoint submission, the review document |
| Microsoft Copilot **[YOURS: confirm]** | Estimating a grade from the rubric (`A4_Scoreboard_Copilot.pdf`). It wrote no project code. That score is unofficial |

Claude's sandbox had **no internet access**. It ran the automated tests there, but it could not call the Cito API, Liquipedia or the optional AI report writer's API. Those were only tested with fake responses, and the live API run was mine.

# 3. AI inside the finished product

- **Reports.** The default report writer is a plain template with no AI. An **optional** LLM writer (Claude through the API, switched on only if `ANTHROPIC_API_KEY` is set and the `anthropic` package is installed, model set by `CS2PM_MODEL`) can phrase the report instead.
- **Guardrails.** The LLM receives only numbers computed by Python and is told not to invent any. A verifier (`cs2pm/verify.py`) then checks every number in the text. A draft with an unsupported number gets one retry, then is replaced by the template report.
- **What the LLM never does.** All statistics, verdicts, picks and bans are computed by ordinary Python, never by an AI.

# 4. Prompt log

These are my actual messages (typos kept). Pasted documents are described in brackets. "Continue" was also sent several times when a long task was cut off.

| # | My prompt | What Claude produced | My decision or action |
|---|---|---|---|
| 1 | [pasted my instructor's proposal feedback] "Read this and tell me what to fix and what I can do to make a project that makes sense for the scope of MIS" | A list of fixes and an MIS framing: opponent scouting and roster decision support, with user, decisions and information flow | Used that framing for the project |
| 2 | "Create a Claude Doc from your last answer." | A Claude Doc of the fixes | |
| 3 | [pasted the capstone assignment] "Can you use both documents to build, use all skills and build a website, if there are any issues or questions ask me them before fully wokring though" | Three questions before building | See 3a |
| 3a | My answers: "Flask app with HTML pages, downloadable to run locally"; "I don't have one yet, so use realistic sample data for now"; "Code + proposal + requirements, user guide, and testing plan" | The first complete application (database, importers, analysis, charts, verified reports, scraper, web app, templates, tests) and the first documents | I chose Flask, a local website, sample data for the start, and the document set |
| 4 | "https://citoapi.com/dashboard/ Pull CS2 pro data from this website" | It could not open that page (the site blocks automated access and the sandbox had no internet). It read Cito's public API documentation and wrote a budgeted Cito API importer with tests on fake responses. While writing those tests it found a CSRF bug in its own earlier code and fixed it | I later ran the importer against the real API |
| 5 | "can you test the API and any bugs that may come with it" | Explained it could not reach the API from its sandbox and how to test it myself | Sent a key in chat in my next message; I **revoked it** afterwards |
| 6 | "Give me the link to this file" / "what would a link to the website be and how would I acess it" / "Why cant I run the code in vscode in the terminal" | Explanations only (the site runs locally at 127.0.0.1; troubleshooting steps). No code | Ran the site locally in VS Code |
| 7 | [pasted the checkpoint assignment] "Do this on the assignment so far" | A checkpoint document: requirements, plan, design, UI sketch, test plan, status, problems, confidence | **[YOURS: say whether and how you edited it before submitting.]** |
| 8 | "No team members, estimate is ok, I revoked the api key i poster earlier, use a graphical mockup, and to the one shot part talk about how the API is not integrated yet, the lack of design, and other factors that come to you" | Rewrote it as a solo project, made four graphical mockups, and added a section comparing the project with a one-shot AI build | Told Claude I work alone and had revoked the key |
| 9 | [pasted the peer-review assignment] "Find a partner(s) and review their checkpoint items ... (Do this on the project and include the fact that you did it)" | A review of my own checkpoint, written by Claude and labeled as AI-written, not a classmate's review | **[YOURS: say whether you also did a real peer review.]** |
| 10 | "make this shorter" | Shortened that review | |
| 11 | "I still need a login for the website can you code that as well and how I can add the API" | Login, roles, server-side sessions, lockout, an account command-line tool, and a `.env` file for keys | Asked for it |
| 12 | "Add Cache to the map pool" | Added Cache to the map list | Asked for it |
| 13 | "I have removed the sample data and gotten the API to work, I want you to make the website to look more professional while keeping its feature and removing any of the sample data" | A new interface design, all sample data removed from the app (a test-only fixture remains in `tests/`), and a fix for a "nan%" display bug it noticed in screenshots | I removed the sample data myself, got the real API sync working, and set the goals for the redesign |
| 14 | [uploaded the grading rubric and an AI-estimated assessment] "Read these 2 and tell me what decisions can be made to create the best project in these requirements while not going too far" | A prioritized list of improvements, based on the rubric | Chose to do them |
| 15 | "can you do this all" | This round's changes: team names matched without regard to case, evidence rules for pick and ban suggestions, assertions, cleanups, a documents folder, a database backup command and a CSV converter. While researching it found that Overpass had left the active map pool in July 2026 and fixed that | |
| 16 | "Can you summarize me this project and write me the ai documentation" | This file | |

# 5. What Claude generated

| Area | Claude's work |
|---|---|
| Data layer: `cs2pm/db.py`, `importers.py`, `cito.py`, `scraper.py` | Database schema and constraints, migrations, CSV import and export with row-level checks, the Cito API client, the Liquipedia scraper |
| Analysis: `cs2pm/analysis.py`, `charts.py` | Win-rate intervals, significance test, roster-impact verdicts, scouting, pick and ban rules, charts |
| Reports: `cs2pm/report.py`, `verify.py` | Template and optional LLM writer, number verification, retry and fallback |
| Security: `cs2pm/auth.py`, `app.py` | Accounts, password hashing, sessions, lockout, roles, CSRF, headers, error pages |
| Web: `templates/`, `static/` | All pages, the design and the JavaScript |
| Tests: `tests/` (201 tests) | All tests and the synthetic league used by them |
| Documents: `docs/`, `README.md`, this file | All drafts |

# 6. Decisions that were mine

- The project topic and the target user (a collegiate CS2 team manager), from my own proposal and my instructor's feedback.
- Using Flask and a website I run locally.
- Which features to ask for next: the real data source, login, the map pool change, and the redesign.
- Removing the sample data, and revoking the key I had exposed.
- Which rubric items to act on, and what to leave alone.
- Clean up, many maps were left by accident
- Startup page, forgot I had only made a login page with no signup
- No teammate, soley done by me without a classmate

## 7. How I checked the AI's work

- **Automated tests:** 201 tests that I can run with one command. Claude also broke the code on purpose in several places (the login gate, the CSRF check, the lockout, the number verifier, the evidence rules and others) to confirm the tests fail when they should.
- **Live use:** I ran the app in VS Code and synced real data from the Cito API. **[YOURS: say what you looked at and anything you found wrong.]**
- **Checking facts:** Claude's competitor and map-pool statements come from web searches on 11 December 2026, cited in `docs/proposal.md`.

## 8. Mistakes the AI made and how they were found

| Mistake | How it was found |
|---|---|
| A CSRF check let an empty token pass in a fresh session | Writing tests for the API route |
| Maps nobody had played showed as "nan%" | Screenshots during the redesign |
| The default map pool still contained Overpass, so suggestions could include a retired map | Research for the competitor comparison |
| The team-merge tool could not tell "MOUZ" from "Mouz" | Its own test failed |
| Earlier documents described a sample league and a different map pool | Re-reading them against the code |

## 9. Limits and honesty notes

- The same AI wrote the code and most of the tests, so they can share blind spots. Real-data runs and testing with people matter more than the test count.
- The "peer review" in the checkpoint was written by AI about my own project. It is not a classmate's review.