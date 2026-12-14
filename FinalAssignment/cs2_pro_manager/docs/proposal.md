# Project proposal: CS2 Pro Manager

A scouting and roster decision support system for collegiate and amateur Counter-Strike 2 teams.

## 1. Purpose and the MIS problem

**User.** The manager or analyst of a collegiate or amateur team. They usually have no paid analyst, and existing stat sites report results rather than answer the questions a manager faces before a match.

**Decisions supported**

- Which maps should we pick and ban against this opponent, based on how they play with their current lineup?
- Is a team's recent form real, or an artifact of a few matches after a roster change?
- Did a roster swap actually change a team's results?

**Problem.** Managers scout by hand across scattered sites. They cannot easily separate performance before and after a roster change, they cannot tell when a number rests on too few games, and they have no time to write findings up.

**Solution.** The system consolidates match and roster data, measures the effect of roster changes with explicit confidence limits, refuses to conclude from too little data, and writes a short report in which every number is checked against the computed statistics.

## 2. Information flow

| Stage | What happens |
|---|---|
| Data in | Pro matches and roster changes from the Cito API; optional CSV imports; optional Liquipedia scrape |
| Processing | Validation at import, storage in SQLite with database-level constraints, pandas analysis (before and after windows, win-rate intervals, head-to-head, per-map edges) |
| Information out | Verdict banners, charts, pick and ban suggestions, a verified written report, CSV export |
| Decision | Map veto and match preparation, and how much weight to give a team's older results |

## 3. People and process

- **When it is used:** in the days before a match, once the opponent is known and before the veto.
- **Who can do what:** admins load and manage data; viewers read analyses and download CSVs. Accounts are created by an admin from the terminal.
- **If the data is wrong:** imports reject malformed rows with a line number and reason, duplicates are ignored, and every number is shown next to its sample size. The tool says plainly when there is too little data.

## 4. Success measures

| Measure | Target | How it is checked |
|---|---|---|
| Report accuracy | 100% of numbers in every displayed report match the computed statistics | The verifier runs on every report; `tests/test_report.py` |
| Honesty about uncertainty | No conclusion or recommendation from a thin sample | `tests/test_analysis.py`, `tests/test_upkeep.py` |
| Time saved versus manual scouting | **[YOURS: time one manual scouting session against one session with the tool]** | Stopwatch comparison |
| Usability | Classmates finish the five test tasks without help | `docs/test-plan.md`, section 5 |

## 5. Existing tools and how this differs

Searched on 11 December 2026. Findings are paraphrased from the pages' own descriptions.

| Tool | What it does (per its page) | Gap this project fills |
|---|---|---|
| FACEIT browser extensions (PeekStats, FACEIT Scout, Mappio, Recon, PreMatch, FACEIT Extender) | Per-map win rates, veto suggestions and player stats inside FACEIT match rooms; some add predictions and paid tiers | Aimed at FACEIT lobbies and players, not scouting a named team; the pages found do not describe separating results before and after a roster change or refusing to advise on thin data |
| csdb.gg veto simulator | Simulates a veto between two teams using win-probability models built on PandaScore data | A model that outputs probabilities; the page found does not describe showing the sample behind them, comparing before and after a roster change, or writing a verified report |
| Blitz.gg scouting report overlay | Shows player data with the number of matches it is based on | Player-level, in-game overlay |
| HLTV and similar sites (from the instructor's feedback) | Ratings, map stats and head-to-head records | Report results but do not compare a team before and after a lineup change |

Sources: addons.mozilla.org (PeekStats), chromewebstore.google.com (FACEIT Scout, Mappio, Recon, PreMatch), faceit-extender.onrender.com, csdb.gg, blitz.gg.

The original parts of this project are the roster-impact analysis, scouting restricted to the period since each team's latest roster change, evidence gates on recommendations, and the number-verified reports.

**One-shot AI comparison. [YOURS: run this and record it.]** Give an AI exactly: "Build a Streamlit dashboard for CS2 player and team stats with charts." Save the prompt, the output and a screenshot. Then list what it lacks compared with this project: API integration with a request budget, validated multi-source imports, roster-change analysis, small-sample statistics, report verification, login and roles, tests.

## 6. Scope

**In scope:** everything in `docs/requirements.md`.
**Out of scope on purpose:** player-level ratings (HLTV already does this well), machine-learning predictions, hosting on the public internet, two-factor login and password-reset email.

## 7. Risks and how they are handled

| Risk | Handling |
|---|---|
| No free official HLTV API; commercial APIs are rate-limited | Cito API with a free key, a per-sync request budget, and CSV import as a fallback so no single source is required |
| Free plan only covers recent matches | The local database keeps everything fetched; a historical dataset can be imported by CSV (`manage.py convert-csv`) |
| Small samples after a roster change | Refusal below 10 maps, warnings below 20, shrinkage and evidence gates for map suggestions |
| LLM report accuracy | Every number verified; retry then fallback to the template |
| Valve rotates the map pool (Cache replaced Overpass on 8 July 2026) | The active pool and the accepted-history pool are separate settings |
| Heavy use of AI to build the project | `AI_USE.md` records what AI did and what I did |

## 8. AI development strategy

See `AI_USE.md` for what AI generated, how its output was checked, and what is mine.
