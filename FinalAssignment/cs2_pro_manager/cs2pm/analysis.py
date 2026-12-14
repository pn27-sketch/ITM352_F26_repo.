"""Pandas analysis: roster-change impact, head-to-head, and map-veto edges.

Every function here is pure (DataFrames in, dicts out), so it can be tested
without a database or a web server. All rates are percentages (0-100).
"""
import math

import pandas as pd

import config

LONG_SQL = """
SELECT m.match_id, m.played_on, m.map_name, ta.name AS team, tb.name AS opponent,
       m.score_a AS rounds_for, m.score_b AS rounds_against
FROM map_results m
JOIN teams ta ON ta.team_id = m.team_a_id JOIN teams tb ON tb.team_id = m.team_b_id
UNION ALL
SELECT m.match_id, m.played_on, m.map_name, tb.name, ta.name, m.score_b, m.score_a
FROM map_results m
JOIN teams ta ON ta.team_id = m.team_a_id JOIN teams tb ON tb.team_id = m.team_b_id
"""

VERDICT_ADVICE = {
    "insufficient data": "Do not draw a conclusion yet; wait for more maps.",
    "meaningful change": "The shift is unlikely to be chance. Scout the team as a new lineup.",
    "possible change": "There may be a real shift, but it could still be noise. Treat it as a lead, not a fact.",
    "no clear change": "The swap has not visibly changed results. Older results are still a fair guide.",
}


# ---------------------------------------------------------------- loading
def load_long(conn):
    """One row per team per map (each map result appears twice, once per side)."""
    df = pd.read_sql_query(LONG_SQL, conn)
    df["played_on"] = pd.to_datetime(df["played_on"])
    df["won"] = (df["rounds_for"] > df["rounds_against"]).astype(int)
    return df.sort_values(["played_on", "match_id", "map_name"]).reset_index(drop=True)


def load_changes(conn):
    """Roster changes grouped by team and day (an in and an out on one day is one swap)."""
    df = pd.read_sql_query(
        "SELECT t.name AS team, r.changed_on, r.player_in, r.player_out"
        " FROM roster_changes r JOIN teams t ON t.team_id = r.team_id", conn)
    if df.empty:
        return pd.DataFrame(columns=["team", "changed_on", "players_in", "players_out"])
    df["changed_on"] = pd.to_datetime(df["changed_on"])
    join = lambda s: ", ".join(sorted(x for x in s if x))
    out = (df.groupby(["team", "changed_on"])
             .agg(players_in=("player_in", join), players_out=("player_out", join))
             .reset_index().sort_values(["team", "changed_on"]).reset_index(drop=True))
    return out


# ---------------------------------------------------------------- statistics
def wilson_interval(wins, n, z=config.CI_Z):
    """Wilson score interval for a proportion; behaves well with small n."""
    assert 0 <= wins <= n, f"wins ({wins}) must be between 0 and n ({n})"   # internal invariant, not user input
    if n == 0:
        return (0.0, 1.0)
    p = wins / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def two_proportion_p(wins1, n1, wins2, n2):
    """Two-sided p-value for 'the two win rates differ' (pooled z-test)."""
    assert 0 <= wins1 <= n1 and 0 <= wins2 <= n2, "wins cannot exceed maps played"
    if n1 == 0 or n2 == 0:
        return None
    # Under "no real difference" both periods share one win rate, so the standard error uses the pooled rate.
    pooled = (wins1 + wins2) / (n1 + n2)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    if se == 0:
        return 1.0
    z = (wins1 / n1 - wins2 / n2) / se
    return round(math.erfc(abs(z) / math.sqrt(2)), 3)


def summarize(df):
    """Maps played, wins, win rate with 95% interval, and average round difference."""
    n = len(df)
    assert df["won"].isin([0, 1]).all(), "'won' must be 0 or 1"
    if n == 0:
        return {"n": 0, "wins": 0, "win_rate_pct": None, "ci_low_pct": None,
                "ci_high_pct": None, "avg_round_diff": None}
    wins = int(df["won"].sum())
    lo, hi = wilson_interval(wins, n)
    return {"n": n, "wins": wins,
            "win_rate_pct": round(100 * wins / n, 1),
            "ci_low_pct": round(100 * lo, 1), "ci_high_pct": round(100 * hi, 1),
            "avg_round_diff": round(float((df["rounds_for"] - df["rounds_against"]).mean()), 2)}


def _day(ts):
    return None if ts is None or pd.isna(ts) else pd.Timestamp(ts).date().isoformat()


# ---------------------------------------------------------------- roster impact
def last_change_before(changes_df, team, as_of):
    rows = changes_df[(changes_df["team"] == team) & (changes_df["changed_on"] <= pd.Timestamp(as_of))]
    return None if rows.empty else rows["changed_on"].max()


def roster_impact(long_df, changes_df, team, change_date, window=config.DEFAULT_WINDOW):
    """Compare a team's last `window` maps before a roster change with its first `window` after."""
    assert window > 0, "the comparison window must be positive"
    cd = pd.Timestamp(change_date)
    team_maps = long_df[long_df["team"] == team].sort_values(["played_on", "match_id"])
    before = team_maps[team_maps["played_on"] < cd].tail(window)
    after = team_maps[team_maps["played_on"] >= cd].head(window)
    sb, sa = summarize(before), summarize(after)

    p_value = None
    if sb["n"] and sa["n"]:
        p_value = two_proportion_p(sa["wins"], sa["n"], sb["wins"], sb["n"])

    # Verdict thresholds: p < 0.05 is the usual bar for "unlikely to be chance"; p < 0.20 flags a lead worth
    # watching without calling it a finding. Below MIN_SAMPLE maps on either side no verdict is honest.
    smallest = min(sb["n"], sa["n"])
    if smallest < config.MIN_SAMPLE:
        verdict = "insufficient data"
    elif p_value is not None and p_value < 0.05:
        verdict = "meaningful change"
    elif p_value is not None and p_value < 0.20:
        verdict = "possible change"
    else:
        verdict = "no clear change"

    flags = []
    if verdict == "insufficient data":
        flags.append(f"Only {sb['n']} maps before and {sa['n']} after the change. At least "
                     f"{config.MIN_SAMPLE} on each side are needed, so no conclusion is drawn.")
    elif smallest < config.LIMITED_SAMPLE:
        flags.append(f"Fewer than {config.LIMITED_SAMPLE} maps on one side, so the result "
                     "can swing on a few maps.")
    if sa["n"] < window and verdict != "insufficient data":
        flags.append(f"Only {sa['n']} maps have been played since the change (the window is {window}).")

    start = before["played_on"].min() if sb["n"] else cd
    end = after["played_on"].max() if sa["n"] else cd
    others = changes_df[(changes_df["team"] == team) & (changes_df["changed_on"] != cd)
                        & (changes_df["changed_on"] >= start) & (changes_df["changed_on"] <= end)]
    for d in others["changed_on"]:
        flags.append(f"Another roster change on {_day(d)} falls inside this comparison, "
                     "so the effects of the two swaps are mixed together.")

    this = changes_df[(changes_df["team"] == team) & (changes_df["changed_on"] == cd)]
    sb.update(first_date=_day(before["played_on"].min()) if sb["n"] else None,
              last_date=_day(before["played_on"].max()) if sb["n"] else None)
    sa.update(first_date=_day(after["played_on"].min()) if sa["n"] else None,
              last_date=_day(after["played_on"].max()) if sa["n"] else None)
    delta_wr = (round(sa["win_rate_pct"] - sb["win_rate_pct"], 1)
                if sb["n"] and sa["n"] else None)
    delta_rd = (round(sa["avg_round_diff"] - sb["avg_round_diff"], 2)
                if sb["n"] and sa["n"] else None)
    return {
        "type": "roster_impact", "team": team, "change_date": _day(cd), "window_maps": window,
        "players_in": this["players_in"].iloc[0] if len(this) else "",
        "players_out": this["players_out"].iloc[0] if len(this) else "",
        "before": sb, "after": sa,
        "delta_win_rate_pct": delta_wr, "delta_round_diff": delta_rd,
        "p_value": p_value, "p_value_floor": 0.001,
        "verdict": verdict, "advice": VERDICT_ADVICE[verdict], "flags": flags,
        "ci_level_pct": config.CI_LEVEL_PCT,
        "min_sample": config.MIN_SAMPLE, "limited_sample": config.LIMITED_SAMPLE,
    }


def rolling_form(long_df, team, window=10):
    """Rolling win rate (%) over the last `window` maps, for the form chart."""
    t = long_df[long_df["team"] == team].sort_values(["played_on", "match_id"])
    out = pd.DataFrame({"played_on": t["played_on"],
                        "rolling_win_pct": t["won"].rolling(window).mean() * 100})
    return out.dropna().reset_index(drop=True)


# ---------------------------------------------------------------- scouting
def map_breakdown(df, retired=False):
    """Maps played / won / win rate for every map in the active pool (zeros if never played).

    With retired=True, maps that left the pool but appear in the data are listed after the active ones.
    """
    maps = list(config.ACTIVE_POOL)
    if retired:
        maps += sorted(m for m in set(df["map_name"]) if m not in maps)
    grouped = df.groupby("map_name")["won"].agg(n="count", wins="sum")
    grouped = grouped.reindex(maps, fill_value=0).astype(int)
    grouped["win_rate_pct"] = [round(100 * w / n, 1) if n else None
                               for w, n in zip(grouped["wins"], grouped["n"])]
    return grouped.reset_index()


def _none_if_nan(value):
    """pandas turns None into NaN inside a numeric column; a map with no games must stay 'no value'."""
    return None if value is None or value != value else value


def _shrunk(wins, n, k=4):
    """Pull small samples toward 50% so 2-for-2 does not look like a 100% map."""
    return (wins + k / 2) / (n + k)


def _recommend(edges, maps_played):
    """Choose picks and bans, but only from enough evidence.

    Nothing is recommended if either team has fewer than MIN_SAMPLE maps in the period, and a map is only
    eligible when both teams have at least MAP_MIN_SAMPLE games on it. `edges` is sorted best-first.
    """
    thin = [f"{team} has {n} maps" for team, n in maps_played.items() if n < config.MIN_SAMPLE]
    if thin:
        reason = ("Not enough data to recommend picks or bans: " + "; ".join(thin)
                  + f" (at least {config.MIN_SAMPLE} are needed).")
        return {"available": False, "reason": reason, "picks": [], "bans": []}
    eligible = [e for e in edges if not e["low_sample"]]
    picks = [e["map"] for e in eligible if e["edge_pts"] > 0][:2]
    bans = [e["map"] for e in reversed(eligible) if e["edge_pts"] < 0][:2]
    reason = "" if picks or bans else (f"No map has at least {config.MAP_MIN_SAMPLE} games for both teams "
                                       "with a clear edge, so nothing is recommended.")
    return {"available": True, "reason": reason, "picks": picks, "bans": bans}


def scouting(long_df, changes_df, team_a, team_b, since_last_change=True, as_of=None):
    """Head-to-head record plus per-map edges for `team_a` (us) against `team_b` (them)."""
    as_of = pd.Timestamp(as_of) if as_of is not None else long_df["played_on"].max()
    flags, frames, starts = [], {}, {}
    for team in (team_a, team_b):
        df = long_df[(long_df["team"] == team) & (long_df["played_on"] <= as_of)]
        start = last_change_before(changes_df, team, as_of) if since_last_change else None
        if start is not None:
            df = df[df["played_on"] >= start]
            if len(df) < config.MIN_SAMPLE:
                flags.append(f"{team} has played only {len(df)} maps since its last roster change "
                             f"on {_day(start)}, so its map numbers are unreliable.")
        if df.empty:
            flags.append(f"No maps found for {team} in the selected period.")
        frames[team], starts[team] = df, start

    # The edge is a difference of shrunken win rates (see _shrunk), so a map one team has barely played
    # cannot produce a huge edge from two lucky games.
    edges = []
    mb_a, mb_b = map_breakdown(frames[team_a]), map_breakdown(frames[team_b])
    for (_, ra), (_, rb) in zip(mb_a.iterrows(), mb_b.iterrows()):
        edge = 100 * (_shrunk(ra["wins"], ra["n"]) - _shrunk(rb["wins"], rb["n"]))
        edges.append({
            "map": ra["map_name"],
            "a_n": int(ra["n"]), "a_wins": int(ra["wins"]), "a_win_rate_pct": _none_if_nan(ra["win_rate_pct"]),
            "b_n": int(rb["n"]), "b_wins": int(rb["wins"]), "b_win_rate_pct": _none_if_nan(rb["win_rate_pct"]),
            "edge_pts": round(edge, 1),
            "low_sample": bool(min(ra["n"], rb["n"]) < config.MAP_MIN_SAMPLE)})
    edges.sort(key=lambda e: e["edge_pts"], reverse=True)
    recommendation = _recommend(edges, {team_a: len(frames[team_a]), team_b: len(frames[team_b])})
    picks, bans = recommendation.pop("picks"), recommendation.pop("bans")

    direct = long_df[(long_df["team"] == team_a) & (long_df["opponent"] == team_b)
                     & (long_df["played_on"] <= as_of)]
    h2h = {"n": len(direct), "wins_a": int(direct["won"].sum()),
           "wins_b": int(len(direct) - direct["won"].sum()),
           "last_played": _day(direct["played_on"].max()) if len(direct) else None}

    return {
        "type": "scouting", "team_a": team_a, "team_b": team_b, "as_of": _day(as_of),
        "since_last_change": since_last_change,
        "a_form": {**summarize(frames[team_a]), "since": _day(starts[team_a])},
        "b_form": {**summarize(frames[team_b]), "since": _day(starts[team_b])},
        "head_to_head": h2h, "map_edges": edges, "recommendation": recommendation,
        "recommended_picks": picks, "recommended_bans": bans, "flags": flags,
        "ci_level_pct": config.CI_LEVEL_PCT, "min_sample": config.MIN_SAMPLE,
        "map_min_sample": config.MAP_MIN_SAMPLE,
    }
