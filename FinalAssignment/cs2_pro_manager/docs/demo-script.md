# Demo script (about 7 minutes)

## Before you record

- [ ] Load real data. If the free Cito plan only gave about 30 days, also import one historical dataset so roster impact has enough maps (`manage.py convert-csv`, then the Data page).
- [ ] Run `python manage.py backup` and keep the copy.
- [ ] Pick the three examples you will show: **(a)** two teams with lots of data, **(b)** a team with few maps since its latest change, **(c)** a roster change with enough maps on both sides. Write them on a card.
- [ ] Create a viewer account for the roles demo.
- [ ] Close other tabs, hide notifications, turn off anything that shows keys or passwords. Do not show `.env`.
- [ ] Test the microphone. Record a 10 second sample and listen to it. Poor audio costs marks.
- [ ] Rehearse twice, with a timer.

## Script

| Time | Show | Say |
|---|---|---|
| 0:00 | Title slide or the Overview page | "This is CS2 Pro Manager, a scouting and roster decision tool for collegiate team managers. It answers: did a roster swap help, what should we pick and ban, and can I trust the numbers?" |
| 0:30 | The problem | The manager's three decisions and why existing sites do not answer them (`docs/proposal.md`, section 5) |
| 1:00 | Login page, then the Data page | "Every page needs an account. Admins load data; viewers can only read." Show the Cito sync form (not the key), a CSV import with a bad row, and the line-numbered rejection |
| 2:00 | **Scout an opponent** with example (a) | Read the pick and ban, point at the edge chart and the hatched thin bars, then the form table showing "since latest roster change" |
| 3:00 | Example (b) | "Here the app refuses to recommend. It says which team has too few maps. That is deliberate." |
| 3:45 | **Roster impact** with example (c) | Verdict banner, the before and after tiles, the interval whiskers, the warning if present. "It will not show a conclusion when there are under 10 maps on a side." |
| 4:45 | **Write a verified report** | "Python computes every number. The writer only phrases them. This line shows every number was checked." Mention the optional AI writer and the retry-then-fallback rule |
| 5:30 | Terminal: `python -m unittest discover -s tests -t .` | "201 tests pass, and I broke the code on purpose to check they fail when they should." |
| 6:00 | `AI_USE.md` | "Claude generated most of the code. This file records what was AI, what I decided, and how I checked it." State plainly what you did yourself |
| 6:40 | Stretch goal and close | "The stretch goal is evidence-aware analysis: small-sample statistics, evidence gates, and number-verified reports." |

## If something goes wrong

- **Live sync fails:** say so, and continue with the data already loaded. Do not retry on camera more than once.
- **Port in use:** use `flask --app app run --port 5001`.
- **Database problem:** stop the app, copy the backup over `instance/cs2pm.db`, restart.
- **Page slow:** say what it is doing (pandas and chart drawing) and keep talking.

## Rubric reminders

- Explain what you are doing as you do it; silence reads as an unprepared demo.
- Show at least one error being handled (the bad CSV row, the refusal, the lockout).
- Disclose AI use clearly, and say what is yours.
