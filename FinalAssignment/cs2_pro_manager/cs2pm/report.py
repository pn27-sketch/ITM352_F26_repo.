"""Grounded report writer.

Design rule: Python computes, the writer explains. The writer (a deterministic
template, or an optional LLM) is given a facts dictionary and may only phrase it.
Every report is then run through verify.verify_numbers. An LLM draft with an
unsupported number gets one retry, and is replaced by the template if it fails again.
"""
import json
import logging
import os
from dataclasses import dataclass
from importlib.util import find_spec

import config
from cs2pm.verify import VerifyResult, verify_numbers

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You write short scouting reports for an amateur esports team manager.
Rules you must follow:
1. Use only numbers that appear in the FACTS JSON. You may round, but never change a value.
2. Never calculate a new number: no sums, differences, averages or percentages of your own.
3. Put the sample size (number of maps) next to every win rate you mention.
4. Mention every item in "flags". If verdict is "insufficient data", say plainly that no conclusion can be drawn.
5. Do not explain why a result happened; the data cannot show causes.
6. Write plain paragraphs, under 250 words, with no lists and no numbering.
7. Spell team, player and map names exactly as given."""


def build_prompt(facts):
    return "FACTS (JSON):\n" + json.dumps(facts, indent=1, default=str) + "\n\nWrite the report now."


# ---------------------------------------------------------------- template writer
def _rate(s):
    return f"{s['wins']} of {s['n']} maps ({s['win_rate_pct']:.1f}%)"


def _impact_text(f):
    b, a, team = f["before"], f["after"], f["team"]
    ins, outs = f["players_in"] or "no player recorded", f["players_out"] or "no player recorded"
    paras = [f"{team} changed its roster on {f['change_date']} (in: {ins}; out: {outs}). "
             f"Each side of the comparison uses up to {f['window_maps']} maps."]
    if b["n"] == 0 or a["n"] == 0:
        paras.append(f"There are {b['n']} maps before the change and {a['n']} after, "
                     "so the two periods cannot be compared.")
    else:
        ci = f["ci_level_pct"]
        paras.append(
            f"Before the change, {team} won {_rate(b)}, with a {ci}% interval of "
            f"{b['ci_low_pct']:.1f}% to {b['ci_high_pct']:.1f}% and an average round difference of "
            f"{b['avg_round_diff']:+.2f}. After it, {team} won {_rate(a)}, with a {ci}% interval of "
            f"{a['ci_low_pct']:.1f}% to {a['ci_high_pct']:.1f}% and an average round difference of "
            f"{a['avg_round_diff']:+.2f}.")
        if f["verdict"] != "insufficient data":     # never show a p-value built on a tiny sample
            p = f["p_value"]
            p_text = f"p < {f['p_value_floor']}" if p is not None and p < f["p_value_floor"] else f"p = {p:.3f}"
            paras.append(f"The win rate moved by {f['delta_win_rate_pct']:+.1f} percentage points and the "
                         f"average round difference by {f['delta_round_diff']:+.2f} ({p_text}, two-sided).")
    paras.append(f"Verdict: {f['verdict']}. {f['advice']}")
    paras.extend(f["flags"])
    return "\n\n".join(paras)


def _scout_text(f):
    a, b, h = f["team_a"], f["team_b"], f["head_to_head"]
    scope = ("using only maps each team has played since its most recent roster change"
             if f["since_last_change"] else "using all available maps")
    paras = [f"Scouting report for {a} against {b}, with data up to {f['as_of']}, {scope}."]
    for name, form in ((a, f["a_form"]), (b, f["b_form"])):
        if form["n"]:
            since = f" since {form['since']}" if form["since"] else ""
            paras.append(f"{name} has won {_rate(form)}{since}, with a {f['ci_level_pct']}% interval of "
                         f"{form['ci_low_pct']:.1f}% to {form['ci_high_pct']:.1f}%.")
    if h["n"]:
        paras.append(f"In direct meetings, {a} has won {h['wins_a']} of {h['n']} maps against {b}; "
                     f"the last was on {h['last_played']}.")
    else:
        paras.append(f"{a} and {b} have no recorded maps against each other.")
    edges = {e["map"]: e for e in f["map_edges"]}

    def describe(m):
        e = edges[m]
        thin = " (thin data)" if e["low_sample"] else ""
        return f"{m} (edge {e['edge_pts']:+.1f} points, {e['a_n']} vs {e['b_n']} maps{thin})"

    if f["recommended_picks"]:
        paras.append(f"Maps to pick for {a}: " + "; ".join(describe(m) for m in f["recommended_picks"]) + ".")
    if f["recommended_bans"]:
        paras.append(f"Maps to ban for {a}: " + "; ".join(describe(m) for m in f["recommended_bans"]) + ".")
    if f["recommendation"]["reason"]:
        paras.append(f["recommendation"]["reason"])
    paras.append("An edge compares the two teams' win rates on a map after pulling small samples "
                 f"toward an even split, so a map with fewer than {f['map_min_sample']} games for either team "
                 "is marked as thin data and should be treated as a guess.")
    paras.extend(f["flags"])
    return "\n\n".join(paras)


def template_report(facts):
    if facts["type"] == "roster_impact":
        return _impact_text(facts)
    if facts["type"] == "scouting":
        return _scout_text(facts)
    raise ValueError(f"unknown report type: {facts['type']}")


# ---------------------------------------------------------------- optional LLM writer
def anthropic_llm(facts, feedback=None):
    """Ask Claude to phrase the facts. Reads ANTHROPIC_API_KEY from the environment."""
    import anthropic
    client = anthropic.Anthropic(timeout=30.0)
    prompt = build_prompt(facts)
    if feedback:
        prompt += (f"\n\nYour previous draft used numbers that are not in FACTS: {feedback}. "
                   "Rewrite it using only numbers from FACTS.")
    msg = client.messages.create(model=config.LLM_MODEL, max_tokens=700, system=SYSTEM_PROMPT,
                                 messages=[{"role": "user", "content": prompt}])
    return "".join(block.text for block in msg.content if block.type == "text")


def default_llm():
    """The LLM writer if a key is set and the SDK is installed, else None."""
    if os.environ.get("ANTHROPIC_API_KEY") and find_spec("anthropic"):
        return anthropic_llm
    return None


@dataclass
class Report:
    text: str
    source: str
    verification: VerifyResult
    rejected_draft: str = ""
    rejected_numbers: tuple = ()


def generate_report(facts, llm=None, use_llm=True):
    """Write a report and verify it. `llm` is injectable so tests need no network."""
    writer = llm or (default_llm() if use_llm else None)
    if writer is None:
        text = template_report(facts)
        return Report(text, "Template writer", verify_numbers(text, facts))

    feedback, last_draft, last_bad = None, "", ()
    for _ in range(2):
        try:
            draft = writer(facts, feedback)
        except Exception as exc:    # third-party failure (network, auth, quota): fall back, but log it
            logger.warning("LLM report writer failed: %s", exc, exc_info=True)
            text = template_report(facts)
            return Report(text, "Template writer (the AI writer was unavailable)",
                          verify_numbers(text, facts))
        check = verify_numbers(draft, facts)
        if check.ok:
            return Report(draft, "AI writer", check)
        feedback, last_draft, last_bad = ", ".join(check.unverified), draft, tuple(check.unverified)

    text = template_report(facts)
    return Report(text, "Template writer (the AI draft was rejected)", verify_numbers(text, facts),
                  rejected_draft=last_draft, rejected_numbers=last_bad)
