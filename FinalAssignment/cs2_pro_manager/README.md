# CS2 Pro Manager

A scouting and roster-decision support system for amateur and collegiate Counter-Strike 2 team managers.
It answers three questions: *Did that roster swap actually help? What should we pick and ban against this
opponent? Can I trust this number?*

Python 3.10+ and a web browser are all you need. The app ships with no data: you bring your own from the Cito API or CSV files.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py create-user yourname --role admin    # asks for a password (10+ characters)
python app.py                      # open http://127.0.0.1:5000 and log in
```

Everything except the login page needs an account. There is no sign-up page on purpose: accounts are made with `manage.py`.
Roles: **admin** can import, sync, scrape, delete and use the AI writer; **viewer** can only look and download CSVs.
Other commands: `python manage.py list-users`, `set-password NAME`, `delete-user NAME`.

Then log in as an admin and open **Data and imports** to add data (see below). Once it has data, try:

1. **Scout an opponent**: pick your team and a rival for a map pick and ban suggestion, then **Write a verified report**.
2. **Roster impact**: pick a team and one of its roster changes to see whether results really moved, with a plain verdict.
3. **Teams**: browse every team, its form, roster changes and map record.

## Adding data

Use **Data and imports** to sync from the Cito API (set `CITO_API_KEY` first, see below) or to import CSV files. CSV files must be UTF-8 with these headers:

| File | Required columns | Notes |
|---|---|---|
| Map results | `match_id, played_on, map_name, team_a, team_b, score_a, score_b` | optional `event`; dates `YYYY-MM-DD`; one row per map |
| Roster changes | `team, changed_on, player_in, player_out` | leave one player blank for a pure signing or departure |

Rows with problems are rejected with a line number and reason; good rows still import. Re-importing a file is safe.
Free historical datasets exist on Kaggle and GitHub; rename or reshape their columns to match the table above.
The default map pool is Ancient, Anubis, Cache, Dust2, Inferno, Mirage, Nuke and Overpass. Valve rotates it, so change it with the `CS2PM_MAP_POOL` setting (in `.env`) or in `config.py`.

## Adding your API keys (the easy way: a `.env` file)

1. Copy `.env.example` to `.env` in the same folder as `app.py` (in VS Code: right-click the file, Copy, then Paste and rename).
2. Open `.env` and paste your key after the equals sign, with no spaces or quotes needed:
   ```
   CITO_API_KEY=your_key_here
   ```
3. Save and restart `python app.py`. On the **Data and imports** page you should now see the "Sync from Cito" form (log in as an admin).

`.env` is ignored by Git. Never commit it, share it, or paste a key into chat. Real environment variables, if you set them, take priority over `.env`.

## Optional features

These can go in `.env` (above) or be set as environment variables **before** starting the app.

| Feature | Variable | macOS / Linux | Windows PowerShell |
|---|---|---|---|
| Cito API (pro match data) | `CITO_API_KEY` | `export CITO_API_KEY=...` | `$env:CITO_API_KEY="..."` |
| Liquipedia scraping | `CS2PM_SCRAPER_CONTACT` | `export CS2PM_SCRAPER_CONTACT=you@school.edu` | `$env:CS2PM_SCRAPER_CONTACT="you@school.edu"` |
| AI report writer | `ANTHROPIC_API_KEY` | `export ANTHROPIC_API_KEY=...` | `$env:ANTHROPIC_API_KEY="..."` |

- **Cito API (recommended real-data source):** create a key in your Cito dashboard, set `CITO_API_KEY`, restart, then use **Pull pro matches and roster changes from the Cito API** on the Data page. Enter a few team names or slugs (for example `vitality, mouz`), a number of days, and a request budget. It fetches finished matches with per-map scores and roster changes (transfers). Docs: https://citoapi.com/docs/api/cs2/ . Notes:
  - The free plan is 500 requests a month and only covers recent matches (about 30 days), so sync only the teams you need. Each sync stops at its request budget and imports what it has. Your local database keeps everything, so history builds up if you sync regularly.
  - Roster-impact needs about 10 or more maps on each side of a change, so with a short history it will often say "insufficient data". That is the tool working as intended.
  - If recent matches use a map that is not in your pool (for example Train), rows for it are rejected and the page tells you which. Set `CS2PM_MAP_POOL="Ancient,Anubis,Cache,Dust2,Inferno,Mirage,Nuke,Overpass,Train"` (your list) and sync again.
  - Never paste your key into chat, code or screenshots. If it leaks, revoke it in the Cito dashboard.
- **AI writer:** also run `pip install anthropic`. A checkbox appears next to "Write a verified report". Without it, a built-in template writes the report. Either way, every number is checked against the computed statistics. Change the model with `CS2PM_MODEL`.
- **Scraping:** read https://liquipedia.net/api-terms-of-use first. The scraper identifies itself with your email, waits 30 seconds between live requests, and caches pages for 24 hours.
- Never put keys in code or commit them. Keys are only read from the environment.

## Tests

```bash
python -m unittest discover -s tests -t .      # or: pytest
```

## How it fits together

```
app.py                Flask routes, CSRF, validation, error pages
config.py             thresholds, map pool, limits (no secrets)
cs2pm/db.py           SQLite schema (constraints enforce the data rules)
cs2pm/importers.py    CSV import/export with row-level validation
cs2pm/analysis.py     pandas: roster impact, head-to-head, veto edges, confidence
cs2pm/charts.py       matplotlib charts
cs2pm/report.py       template + optional LLM writer, with retry and fallback
cs2pm/verify.py       checks every number in a report against the computed facts
cs2pm/auth.py         accounts, password hashing, server-side sessions, lockout
cs2pm/cito.py         Cito API client (budgeted) and response mappers
manage.py             create and manage accounts from the terminal
cs2pm/scraper.py      polite Liquipedia scraper
templates/, static/   HTML and CSS
tests/                176 tests, using a synthetic league in tests/league.py (never loaded by the site)
```

## Known limits (read before you submit or rely on it)

- **The Cito importer was written from Cito's public docs and its automated tests use fake responses shaped like them.** It has since been run against the live API by the project owner. If Cito changes a field name, the mapper functions near the top of `cs2pm/cito.py` are the only places to adjust.
- **The scraper's table selectors are unverified against the live Liquipedia site.** `parse_transfers()` is tested on a fixture that assumes a four-column table (date, player, old team, new team). Inspect a real page and adjust that one function.
- The AI writer has been tested with fake LLM functions, not against the live API.
- Fonts load from Google Fonts when online and fall back to system fonts offline.
- It is a small app meant to run on your own computer: SQLite, data loaded into memory per request, fine for tens of thousands of maps. Login protects it, but if you ever put it on the internet, serve it over HTTPS (set `CS2PM_SECURE_COOKIES=1`), run it with a production server instead of `python app.py`, and keep `instance/` (database and secret key) private.
- Login has no password-reset email or two-factor option. Use `python manage.py set-password NAME`.
- Win rates describe results, not causes. A roster swap that coincides with a better record may not be the reason.
