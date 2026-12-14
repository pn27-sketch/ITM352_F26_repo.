# Test plan and results

## 1. Strategy

Tests focus where the code can break in interesting ways: statistics, parsing of external data, validation at the boundary, access control, and the number verifier. Storage tests use a real SQLite database instead of mocks, so schema constraints are tested for real. Tests are deterministic: no network, a fixed random seed for the synthetic league, and fake network and LLM objects.

| Level | What it covers | Where |
|---|---|---|
| Unit | Statistics, validation, parsing, the verifier, password and session logic | `tests/test_analysis.py`, `test_importers.py`, `test_report.py`, `test_scraper.py`, `test_cito.py`, `test_auth.py`, `test_upkeep.py` |
| Integration | Routes through Flask's test client against a real temporary database, including login, roles, imports and reports | `tests/test_app.py`, `test_auth.py`, `test_cito.py`, `test_upkeep.py` |
| Security | CSRF, open redirects, lockout, session expiry, role limits, injection and escaping, inline styles blocked by the CSP | `tests/test_app.py`, `test_auth.py` |
| Deliberate-break checks | Break core logic on purpose and confirm the tests fail | section 4 |
| Acceptance (manual) | A person works through each feature on real data | section 5 |
| User acceptance | Classmates complete realistic tasks | section 6 |
| Performance | Page times on a few thousand maps | section 7 |

The synthetic league in `tests/league.py` (16 fictional teams, about 2,700 maps) exists only for the tests. The website never loads it.

## 2. Automated tests

Run everything with `python -m unittest discover -s tests -t .` (or `pytest`). **Current result: 201 tests, all passing.**

| File | Tests | What it checks |
|---|---|---|
| `test_analysis.py` | 28 | Wilson interval values and bounds, p-value edge cases, every verdict threshold, window size, overlap detection, picks and bans, shrinkage, since-latest-change filtering, planted scenarios, no NaN for maps with no games |
| `test_importers.py` | 18 | Valid and duplicate imports, each kind of bad row with its line number, case-insensitive map names, missing columns, bad encodings, schema constraints, spreadsheet-formula protection on export, current default pools |
| `test_report.py` | 15 | The verifier accepts real numbers and rejects invented ones, rounding rules, names and dates ignored, template reports always verify, LLM retry and fallback |
| `test_scraper.py` | 16 | Fixture parsing, unsafe page titles, contact required, cache and rate limit, HTTP, network and malformed responses |
| `test_cito.py` | 28 | Response mapping including forfeits, key never in errors or logs, timeouts, status-code messages, request budget, pagination, repeat syncs, unsafe ids, the Data page route |
| `test_app.py` | 26 | Every page, status codes for bad input, SQL injection attempt, escaping, CSRF, upload limits, security headers, no NaN, no blocked inline styles |
| `test_auth.py` | 44 | Hashing, validation, lockout and its expiry, session expiry, logout and replayed cookies, deleted users, open redirects, CSRF rotation, role limits, the account tool |
| `test_upkeep.py` | 26 | Case-insensitive team names, duplicate merging, backup, CSV converter, evidence gates on suggestions, active versus retired maps, assertions, case-insensitive URLs |

## 3. Requirement to test traceability

The right-hand column of `docs/requirements.md` names the test file for every requirement (R1 to R22 and N1 to N5). Every requirement has at least one test file. Usability (N4) is covered by the classmate test in section 6.

## 4. Deliberate-break checks

For each item the code was broken on purpose, the suite was run, and at least one test failed. The code was then restored.

| Broken behavior | Result |
|---|---|
| The verifier accepts every number | Tests failed |
| Scouting ignores roster changes | Tests failed |
| CSRF check removed | Tests failed |
| Role check does nothing | Tests failed |
| Login gate removed | Tests failed |
| Lockout disabled | Tests failed |
| Logout keeps the server session | Tests failed |
| Open redirects allowed | Tests failed |
| Sessions never expire | Tests failed |
| NaN fix removed | Tests failed |
| Team-size evidence gate removed | Tests failed |
| Thin maps eligible for suggestions | Tests failed |
| Team lookup case-sensitive again | Tests failed |
| Internal assertions removed | Tests failed |

Why this matters: the same AI wrote most of the code and tests, so a passing suite alone could hide shared mistakes. These checks show the tests actually guard the behavior.

## 5. Manual acceptance tests (real data)

Run after logging in as an admin with data loaded. Expected results describe behavior, because real numbers change.

| ID | Steps | Expected |
|---|---|---|
| A1 | Open any page while logged out | Redirected to the login page |
| A2 | Enter a wrong password six times | The same message each time, then a lockout message |
| A3 | Import a CSV with one good row and one bad date | One row added, one rejected with its line number |
| A4 | Import a CSV missing a required column | An error naming the missing column; nothing changes |
| A5 | Import the same file twice | The second import adds nothing |
| A6 | Sync one team from Cito (7 days, budget 5) | Matches and maps added, credits shown, no key visible |
| A7 | Scout two teams with plenty of data | A pick and a ban, an edge chart, and a verified report |
| A8 | Scout a team with only a few maps since its latest change | "Not enough data to recommend picks or bans", naming the team and its map count |
| A9 | Roster impact for a change with few maps afterward | "Insufficient data", no p-value |
| A10 | Open a scouting URL with the team names in different capitalisation | The page works and shows the stored spelling |
| A11 | Log in as a viewer | Read-only pages; no import or delete forms; a direct POST gives 403 |
| A12 | Run `manage.py backup`, then `list-duplicate-teams` | A file in `instance/backups/`; a duplicate list or "No duplicate team names" |
| A13 | View each page at phone width | Menu collapses; tables scroll; nothing overlaps |

**Recorded results: [YOURS: run these on your real data and fill in pass or fail with the date.]**

## 6. User acceptance test (classmates)

**Participants:** 2 to 3 classmates who have not seen the app. **Method:** give each person the task card without help, watch silently, and note where they hesitate. Do not explain the tool first.

Tasks:

1. Log in and find the team with the most recent roster change.
2. Find out whether that team's results changed after the change, and say how sure the tool is.
3. Choose your own team and an opponent and say which map to ban.
4. Generate a report and say whether its numbers can be trusted, and why.
5. Download the map results as a CSV file.

Success: the task is finished correctly without help. **[YOURS: fill in the table.]**

| Participant | Task | Done (Y/N) | Time | Where they hesitated or erred | What I changed |
|---|---|---|---|---|---|
| | 1 | | | | |
| | 2 | | | | |
| | 3 | | | | |
| | 4 | | | | |
| | 5 | | | | |

## 7. Performance

Measured on the synthetic league (about 2,700 maps) on the development machine, median of 5 requests per page:

| Page | Median time |
|---|---|
| Overview | 1 ms |
| Teams list | 33 ms |
| Team page | 99 ms |
| Scouting | 104 ms |
| Roster impact (with two charts) | 162 ms |
| Data | 1 ms |

All are well under one second. **[YOURS: repeat on your real database and write the numbers here. If any page takes over one second, say so.]** Each request loads the data into pandas, which is fine for tens of thousands of maps; caching would be the next step only if real data proves slow.

## 8. Known gaps

- The live Cito API was exercised by me by hand, not by automated tests (the tests use responses shaped like Cito's documentation).
- The Liquipedia parser and the in-app LLM writer have no live tests.
- Classmate results (section 6) and real-data acceptance results (section 5) must be filled in.
