# Software design

## 1. Architecture

```mermaid
flowchart LR
  CSV[CSV files] --> IMP[importers.py]
  CITO[Cito API] --> CC[cito.py] --> IMP
  LP[Liquipedia] --> SC[scraper.py] --> IMP
  IMP --> DB[(SQLite: db.py)]
  DB --> AN[analysis.py]
  AN --> CH[charts.py]
  AN --> RP[report.py] --> VF[verify.py]
  AN --> APP[app.py: Flask routes]
  CH --> APP
  RP --> APP
  AUTH[auth.py: accounts and sessions] --> APP
  APP --> UI[Jinja templates + CSS]
```

Every data source passes through the same validated import path, so the analysis code never sees unchecked data. Analysis functions are pure (DataFrames in, dictionaries out), so a report can only contain numbers the analysis produced.

## 2. Libraries

| Library | Why |
|---|---|
| Flask, Jinja2 | Web application and templates; small and fits the course's web topics |
| pandas, numpy | Loading, grouping and rolling statistics |
| matplotlib | Statistical charts (line, bar with error bars, diverging bar), drawn server side with the thread-safe `Figure` class |
| sqlite3 (standard library) | Storage with constraints; no server to run |
| requests, BeautifulSoup4 | API calls and web scraping |
| Werkzeug (installed with Flask) | scrypt password hashing |
| anthropic (optional) | LLM report writer |
| unittest (standard library) | Tests, so nothing extra is needed to run them |

## 3. Data model

| Table | Purpose and key rules |
|---|---|
| `teams` | `name` unique, **case-insensitive** (unique index on `name COLLATE NOCASE`), 1 to 80 characters |
| `map_results` | One row per map. Two different existing teams, scores not negative and not equal, a real ISO date, unique `(match_id, map_name)` |
| `roster_changes` | A player in, out or both; source is `csv`, `scrape` or `api`; unique per team, day and players |
| `users` | Username (3 to 32 characters, unique), password hash, role `admin` or `viewer` |
| `sessions` | Hash of a random token, user, created and last-seen times (deleted with the user) |
| `login_failures` | Username, IP and time, for lockout |
| `scrape_cache` | Cached Liquipedia pages |

The map name is validated in the importer against the accepted pool and not in a CHECK constraint, because Valve changes the pool. `init_db` includes two safe, repeatable migrations (the `api` source, and the case-insensitive name index).

## 4. Modules and key functions

| Module | Responsibility | Key functions |
|---|---|---|
| `app.py` | Routes, access control, CSRF, error pages | `create_app`, `login`, `logout`, `index`, `team`, `impact`, `scout`, `make_report`, `data_import`, `data_cito`, `data_scrape`, `data_clear`, `export` |
| `cs2pm/db.py` | Schema and data upkeep | `connect`, `init_db`, `get_or_create_team`, `find_team`, `find_name_duplicates`, `merge_teams`, `backup_database`, `counts` |
| `cs2pm/importers.py` | CSV in and out | `import_maps_csv`, `import_roster_csv`, `validate_map_row`, `export_maps_csv`, `convert_map_csv` |
| `cs2pm/cito.py` | Budgeted API client | `CitoClient.get`, `pages`, `match_to_rows`, `transfers_to_rows`, `sync` |
| `cs2pm/scraper.py` | Polite scraping | `fetch_page_html`, `parse_transfers`, `scrape_team` |
| `cs2pm/analysis.py` | Statistics | `wilson_interval`, `two_proportion_p`, `summarize`, `roster_impact`, `scouting`, `map_breakdown`, `rolling_form` |
| `cs2pm/charts.py` | Charts | `form_chart`, `impact_chart`, `edge_chart` |
| `cs2pm/report.py` | Report writing | `template_report`, `anthropic_llm`, `generate_report` |
| `cs2pm/verify.py` | Number checking | `verify_numbers`, `collect_numbers` |
| `cs2pm/auth.py` | Accounts and sessions | `create_user`, `authenticate`, `create_session`, `lookup_session`, `safe_next` |
| `cs2pm/errors.py` | Error types with HTTP status and stable code | `ValidationError` (400), `NotFoundError` (404), `ForbiddenError` (403), `AuthenticationError` (401), `LockedOutError` (429), `ExternalApiError` (502) |
| `manage.py` | Terminal tool | `create-user`, `set-password`, `merge-teams`, `backup`, `convert-csv` |

## 5. How the main algorithms work

**Roster impact.** Take the team's last N maps before the change date and first N after (default 30). Each side gets win rate, a 95% Wilson interval (reliable at small n) and average round difference. A pooled two-proportion z-test gives the p-value. Verdict: fewer than 10 maps on a side is "insufficient data"; p below 0.05 is "meaningful change"; below 0.20 "possible change"; otherwise "no clear change". Other roster changes inside the window are flagged.

**Scouting.** For each team the period is either all maps or the maps since its latest roster change. Per map, each team's win rate is shrunk toward 50% (`(wins + 2) / (n + 4)`) so two lucky games cannot look like a dominant map. The edge is the difference of shrunken rates. Picks and bans come from the top and bottom edges, but only if both teams have 10 or more maps in the period, the map has 4 or more games for both, and the map is in the active pool.

**Verified reports.** `generate_report` asks a writer to phrase the computed facts. `verify_numbers` removes names and dates, extracts the remaining numbers, and accepts a number only if it equals a computed value rounded to the number's own precision. A failed LLM draft is retried once with the offending numbers listed, then replaced by the template report.

## 6. Security design

- **Authentication and authorization are separate.** `require_login` runs before every request and denies by default; `admin_required` checks the role on each data-changing route.
- **Sessions** are server-side rows. The cookie holds a random token; only its SHA-256 hash is stored. Logout deletes the row.
- **CSRF** tokens on every POST, rotated at login. A missing session token can never match.
- **Content security policy** allows only same-origin scripts, styles (plus Google Fonts) and images, so templates use classes and never inline styles. A test enforces this.
- **Secrets** (API keys, contact email) come from the environment or `.env`; the session-signing key is created once in `instance/secret_key` with private permissions.

## 7. Error handling design

Errors a person can fix (bad CSV, bad date, unknown team) are 4xx with a message that is always safe to show. Failures of the system or an upstream service are 5xx or 502; details are logged, not shown. Rejected import rows are reported with line numbers while good rows still import. Scraper, API and LLM failures fall back or stop cleanly and never leave partial data.

## 8. Decisions and trade-offs

| Decision | Reason | Cost |
|---|---|---|
| Flask instead of Streamlit | Fits the course's web topics and gives full control of pages, sessions and errors | More code than Streamlit |
| One app factory, no blueprints | The app is under 400 lines of routes and the logic lives in `cs2pm/`. A split would change every endpoint name and risk regressions for little gain | A larger `app.py` than a blueprint layout |
| SQLite | No server, easy to back up and share | One writer at a time, fine for one team |
| Accounts only from the terminal | Nobody who reaches the site can make themselves an account | Less convenient than self sign-up |
| Template writer plus optional LLM | The product always works, and the LLM can never publish an unchecked number | The template reads more plainly |
| Request budget on the API client | A free plan allows only 500 requests a month | A large sync needs several runs |

## 9. Known limits

- The Liquipedia parser was written without access to the live site and is tested on a fixture only.
- The site is built for one team on one machine. Putting it on the internet needs HTTPS (`CS2PM_SECURE_COOKIES=1`), a production server and private `instance/` storage.
- Statistics describe results, not causes.
