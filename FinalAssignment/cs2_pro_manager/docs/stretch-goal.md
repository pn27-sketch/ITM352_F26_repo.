# Stretch goal

## The goal

**Evidence-aware analysis: the application refuses to say more than its data supports, and proves that what it writes is true.**

It has three parts that work together:

1. **A report verifier (`cs2pm/verify.py`).** Python computes every statistic. A writer, either a built-in template or an optional LLM, may only phrase them. The verifier then extracts every number from the finished report and checks it against the computed facts, ignoring names and dates. An LLM draft with an unsupported number gets one retry with feedback, then is replaced by the template report.
2. **Small-sample statistics (`cs2pm/analysis.py`).** Wilson score intervals, a pooled two-proportion z-test, and shrinkage of per-map win rates toward an even split.
3. **Evidence gates.** No conclusion on a roster change with fewer than 10 maps on either side, no pick or ban without 10 maps per team in the period and 4 per map, warnings for overlapping roster changes, and recommendations limited to the current veto pool.

## Why this goes beyond the course

| Idea | What was used | Not covered in class |
|---|---|---|
| Statistical inference on proportions | Wilson interval, two-proportion z-test, shrinkage estimates | Hypothesis tests and interval estimates for small samples |
| Guardrails for generated text | Number extraction, rounding-aware matching, retry with feedback, fallback | Validating AI output against computed data |
| Budgeted REST client | Quota-aware API client with pagination, request budget and error mapping | API clients with rate and credit limits |
| Account security | scrypt password hashes, server-side sessions with idle and absolute timeouts, lockout, CSRF tokens, content security policy | Authentication and session design |
| Data integrity | SQLite constraints as the source of truth, a safe migration, online backup | Constraint-driven schema design |

## How to see it working (about 3 minutes)

1. Open **Roster impact** for a team whose latest change has only a few maps since. The verdict says "insufficient data" and no p-value is shown, even if the raw difference looks large.
2. Open **Scout an opponent** with that team as the opponent. The page says "Not enough data to recommend picks or bans" and names the team and map count.
3. Choose a pair of teams with plenty of data and write a **verified report**. It shows "Every number matched" and how many numbers were checked.
4. Run the tests: `python -m unittest tests.test_report tests.test_analysis tests.test_upkeep`.

## Evidence

| Claim | Where it is tested |
|---|---|
| The verifier rejects an invented number and accepts rounding of a real one | `tests/test_report.py` (`VerifyTests`) |
| Bad LLM drafts are retried, then replaced; an outage falls back safely | `tests/test_report.py` (`LlmGuardrailTests`) |
| The interval and p-value are correct and behave at the edges | `tests/test_analysis.py` (`StatisticsTests`) |
| Verdicts refuse small samples and flag overlaps | `tests/test_analysis.py` (`RosterImpactTests`) |
| Recommendations need enough data and only use the current pool | `tests/test_upkeep.py` (`RecommendationGateTests`, `ActivePoolTests`) |
| The checks fail when the logic is broken | Deliberate-break checks listed in `docs/test-plan.md` |

## Limits

- The verifier checks that numbers exist in the computed facts. It cannot judge whether a sentence *interprets* them well.
- The statistics describe results, not causes. A better record after a roster swap does not prove the swap caused it, and the reports say so.
