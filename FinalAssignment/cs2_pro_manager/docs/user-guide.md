# User guide

## 1. Install and start

1. Install Python 3.10 or newer (python.org; tick "Add Python to PATH" on Windows).
2. Unzip the project. In VS Code choose **File > Open Folder** and pick the folder that directly contains `app.py`.
3. Open a terminal (**Terminal > New Terminal**) and run:

```
python -m venv .venv
.venv\Scripts\activate            # macOS and Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py create-user yourname --role admin
python app.py
```

4. Open http://127.0.0.1:5000 and log in. Stop the app with `Ctrl+C`.

On a Mac, if port 5000 is busy (AirPlay), run `flask --app app run --port 5001` and open port 5001.

## 2. Accounts and roles

There is no sign-up page. Accounts are made in the terminal:

| Command | Does |
|---|---|
| `python manage.py create-user NAME --role admin` | Creates an account (asks for a password, 10 or more characters) |
| `python manage.py list-users` | Lists accounts |
| `python manage.py set-password NAME` | Changes a password and signs that person out everywhere |
| `python manage.py delete-user NAME` | Removes an account (not the last admin) |

**Admin:** import, sync, scrape, delete, use the AI writer. **Viewer:** read analyses, write template reports, download CSVs. After five wrong passwords an account is locked for 15 minutes.

## 3. Adding your API keys

Copy `.env.example` to `.env` (same folder as `app.py`), paste your values after the equals signs, save, and restart. Never share or commit `.env`.

```
CITO_API_KEY=your_key_here
CS2PM_SCRAPER_CONTACT=you@school.edu      # only for Liquipedia scraping
ANTHROPIC_API_KEY=...                      # only for the optional AI report writer
```

## 4. Adding data

The site starts empty. Open **Data and imports** (admin).

**Cito API.** Enter up to 8 team names or slugs (for example `vitality, mouz`), the days back (1 to 90) and a request budget. Each request uses one credit; the free plan allows 500 a month and covers recent matches only. A sync stops cleanly at its budget and imports what it has. Your database keeps everything it fetches, so sync regularly to build history.

**CSV.** Upload map results or roster changes (UTF-8, up to 2 MB). Map results need `match_id, played_on, map_name, team_a, team_b, score_a, score_b` (optionally `event`) with dates like 2026-03-14. Roster changes need `team, changed_on, player_in, player_out`. Bad rows are rejected with a line number; good rows still import; importing a file twice is safe.

**Another dataset (for example from Kaggle).** It must have one row per map. Convert it, then import the result:

```
python manage.py convert-csv their.csv ours.csv --played-on date --map-name map --team-a team1 --team-b team2 --score-a score1 --score-b score2 --date-format %d/%m/%Y
```

Use your own column names after each flag. Rows with an unreadable date or a missing value are dropped and counted.

**Maps.** Pick and ban suggestions use only the current pool (since July 2026: Ancient, Anubis, Cache, Dust2, Inferno, Mirage, Nuke). Older results on retired maps such as Overpass still import and still count toward form. Change either list with `CS2PM_ACTIVE_POOL` and `CS2PM_MAP_POOL` in `.env`.

## 5. Using the pages

**Overview.** Pick your team and an opponent to start scouting, see key counts and the latest roster changes.

**Scout an opponent.** Choose two teams and whether to use all maps or only the maps since each team's latest roster change (recommended). You get a pick and a ban, an edge chart (bars to the right favor your team, hatched bars rest on too little data), form tables, head to head, and a map-by-map table. If either team has fewer than 10 maps in the period, or no map has at least 4 games for both teams, the page says why it will not recommend anything.

**Roster impact.** Choose a team, then one of its changes. The banner gives a verdict:

| Verdict | Meaning |
|---|---|
| Meaningful change | Unlikely to be chance (p below 0.05) |
| Possible change | May be real, may be noise (p below 0.20) |
| No clear change | Results look similar before and after |
| Insufficient data | Fewer than 10 maps on a side; no conclusion is drawn |

Warnings appear for small samples and for another roster change inside the comparison. Change "Maps per side" and recompare to test how sensitive the result is. A better record after a swap does not prove the swap caused it.

**Teams.** Search the list; open a team for form, roster changes and map record.

**Verified report.** "Write a verified report" produces a short written summary. Every number in it is checked against the computed statistics, and the page says how many were checked. Use **Copy report** to paste it elsewhere.

## 6. Keeping your data safe

| Task | Command |
|---|---|
| Back up the database (private copy in `instance/backups/`) | `python manage.py backup` |
| Restore a backup | Stop the app and copy the backup file over `instance/cs2pm.db` |
| Find teams that differ only by capitalisation | `python manage.py list-duplicate-teams` |
| Merge them (keeps KEEP, folds DROP into it) | `python manage.py merge-teams KEEP DROP` |
| Delete everything | Data and imports, "Delete everything" (accounts stay) |

## 7. Troubleshooting

| Message or problem | Fix |
|---|---|
| "python is not recognized" | Use `py` on Windows, or reinstall Python with PATH ticked |
| Scripts disabled when activating the environment (PowerShell) | `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, then activate again |
| ModuleNotFoundError | `python -m pip install -r requirements.txt`, and select the `.venv` interpreter in VS Code |
| "This form has expired" | Reload the page and try again |
| "Missing required column" | The CSV header does not match section 4 |
| "Not connected" on the Cito card | Add `CITO_API_KEY` to `.env` and restart |
| "The Cito API refused the request (HTTP 401)" | The key is wrong or revoked; create a new one |
| "HTTP 429" or credit limit | Wait, shorten the date range, or check your Cito usage |
| Rows rejected for an unknown map | Add the map to `CS2PM_MAP_POOL` and import again |
| Fonts look different offline | The page falls back to system fonts; nothing is broken |
