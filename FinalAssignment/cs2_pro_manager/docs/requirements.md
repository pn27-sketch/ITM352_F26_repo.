# Technical requirements

Status as of 11 December 2026. This document replaces earlier numbering in the checkpoint documents. The "sample league" requirement was withdrawn when all sample data was removed; the automated tests use their own synthetic fixture.

## Functional requirements

| ID | Requirement | Code | Tests |
|---|---|---|---|
| R1 | Import map results and roster changes from CSV. Validate every row, report rejected rows with a line number and reason, and ignore duplicates | `cs2pm/importers.py` | `test_importers.py`, `test_app.py` |
| R2 | Sync pro matches and roster changes from the Cito API for up to 8 named teams over 1 to 90 days, within a per-sync request budget | `cs2pm/cito.py` | `test_cito.py` |
| R3 | Optionally scrape roster changes from Liquipedia within its API terms (contact in User-Agent, one request per 30 s, 24 h cache, host allowlist) | `cs2pm/scraper.py` | `test_scraper.py` |
| R4 | Keep two map lists: the **active pool** for charts and suggestions, and the **accepted pool** (including retired maps) for imports. Both are configurable | `config.py`, `cs2pm/analysis.py` | `test_upkeep.py` (`ActivePoolTests`), `test_importers.py` |
| R5 | Treat team names case-insensitively. Provide tools to find and merge case-variant duplicates | `cs2pm/db.py`, `manage.py` | `test_upkeep.py` |
| R6 | Export both datasets as CSV, back up the database, and convert another dataset into the import format | `cs2pm/importers.py`, `cs2pm/db.py`, `manage.py` | `test_importers.py`, `test_upkeep.py` |
| R7 | Delete all data only after explicit confirmation | `app.py` | `test_app.py`, `test_auth.py` |
| R8 | For a recorded roster change, compare the last N maps before with the first N after: win rates with 95% Wilson intervals, round difference, two-sided p-value, and a verdict (meaningful change, possible change, no clear change, insufficient data) | `cs2pm/analysis.py` | `test_analysis.py` |
| R9 | Warn when fewer than 20 maps are on a side or another roster change falls inside the window. Refuse a conclusion below 10 maps on either side | `cs2pm/analysis.py` | `test_analysis.py` |
| R10 | For two teams show head-to-head and per-map edges, using either all maps or only the maps since each team's latest roster change | `cs2pm/analysis.py` | `test_analysis.py`, `test_app.py` |
| R11 | Suggest picks and bans only with enough evidence: at least 10 maps per team in the period, at least 4 games per map for both teams, and only maps in the active pool. Otherwise say why nothing is suggested | `cs2pm/analysis.py` (`_recommend`) | `test_upkeep.py` |
| R12 | Show team pages with rolling form, roster changes and map record | `app.py`, `cs2pm/charts.py` | `test_app.py` |
| R13 | Write a scouting or roster-impact report with a template writer, or optionally an LLM writer | `cs2pm/report.py` | `test_report.py` |
| R14 | Verify every number in a report against the computed statistics. Retry a bad LLM draft once, then fall back to the template | `cs2pm/verify.py`, `cs2pm/report.py` | `test_report.py` |

## Access and security requirements

| ID | Requirement | Code | Tests |
|---|---|---|---|
| R15 | Every page except login requires an account. Accounts are created only from the terminal | `app.py`, `cs2pm/auth.py`, `manage.py` | `test_auth.py` |
| R16 | Two roles: admin (import, sync, scrape, delete, AI writer) and viewer (read, template reports, CSV download) | `app.py` | `test_auth.py` |
| R17 | Passwords are stored only as salted hashes, at least 10 characters, and not common or containing the username | `cs2pm/auth.py` | `test_auth.py` |
| R18 | Sessions are server-side, expire after 2 idle or 12 total hours, and end at logout, password change and user deletion | `cs2pm/auth.py` | `test_auth.py` |
| R19 | Five failed logins for the same username and IP lock that pair out for 15 minutes. Unknown user and wrong password look identical | `cs2pm/auth.py` | `test_auth.py` |
| R20 | CSRF token on every POST, content security policy, upload type and size limits, HTML escaping, spreadsheet-formula protection on export, parameterized SQL | `app.py`, `cs2pm/importers.py` | `test_app.py`, `test_auth.py` |
| R21 | Log logins, lockouts and denied actions with username and IP, never passwords or keys | `cs2pm/auth.py`, `app.py` | `test_auth.py`, `test_cito.py` |
| R22 | API keys come only from the environment or a Git-ignored `.env` file, and are never shown, stored or logged | `config.py`, `cs2pm/cito.py` | `test_cito.py`, `test_auth.py` |

## Non-functional requirements

| ID | Requirement | How it is met |
|---|---|---|
| N1 | **Robustness.** Bad input gives a clear message and a correct status code (4xx for user errors, 5xx for system errors), never a stack trace | `cs2pm/errors.py`, error handlers in `app.py`, tests in `test_app.py` |
| N2 | **Data integrity.** The database refuses impossible data: a team playing itself, draws, negative scores, impossible dates, unknown teams, duplicate maps, case-variant team names | Constraints in `cs2pm/db.py`, `test_importers.py`, `test_upkeep.py` |
| N3 | **Maintainability.** Logic in small functions in separate modules; pure analysis functions testable without a database or server; settings in one file | `cs2pm/` package, `config.py` |
| N4 | **Usability.** Responsive layout, labels on every field, visible focus, sufficient contrast, clear empty and error states, sample sizes always shown | `templates/`, `static/style.css`; classmate testing in `docs/test-plan.md` |
| N5 | **Performance.** Pages respond in well under one second on a few thousand maps | Measured in `docs/test-plan.md`, section 6 |

## Withdrawn

- Built-in sample league (removed on request; the website ships with no data).

## Out of scope

Player-level ratings, machine-learning predictions, public hosting, two-factor login, password-reset email.
