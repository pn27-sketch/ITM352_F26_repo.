"""Synthetic league used ONLY by the automated tests (the website never loads it).

All teams and players are fictional. Each team has a hidden strength, a per-map bias and scripted
roster changes. Planted scenarios the tests rely on:
  * Harbor Lights   - big improvement after a roster change (a real effect)
  * Ember Collective- a swap that changed nothing
  * Tidewater       - two swaps about three weeks apart (the overlapping-change warning)
  * Northwind       - a swap only about three weeks before the data ends (thin sample)
"""
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd


TEAMS = ["Northwind", "Ember Collective", "Harbor Lights", "Tidewater", "Granite Peak",
         "Volt Syndicate", "Lantern Five", "Copperline", "Saltmarsh", "Redwood Gate",
         "Pale Horizon", "Static Bloom", "Ironbark", "Switchyard", "Moonrise", "Dune Walkers"]
HANDLES = ["vex", "kiro", "slate", "juno", "mako", "tarn", "olin", "brisk", "fenn", "quill",
           "zeph", "rook", "ember", "sable", "wren", "cobalt", "lyra", "pike", "dax", "nori",
           "halo", "ridge", "tusk", "maple", "orbit", "flint", "echo", "birch", "sprig", "talon",
           "onyx", "clover", "drift", "gale", "hawk", "indigo", "jett", "kestrel",
           "lumen", "marlo", "nimbus", "oryx", "pyre", "quartz", "raven", "sol", "thorn",
           "umber", "vale", "wisp", "yarrow", "zinc", "atlas", "bolt", "crest", "dusk", "elm",
           "fable", "glint", "harbor", "iris", "jade", "knox", "loom", "mist", "nova", "opal",
           "pax", "quince", "rune", "storm", "tide", "ursa", "vim", "willow", "xeno", "yew", "zest"]

# Fixed on purpose: if this followed config.MAP_POOL, adding a map would change the whole league and
# every expected number in the tests. Every map here must be in the configured pool.
LEAGUE_MAPS = ("Ancient", "Anubis", "Dust2", "Inferno", "Mirage", "Nuke", "Overpass")

START, END = date(2025, 1, 6), date(2026, 11, 30)
# (team, days after START, strength change). Scripted changes make the demo repeatable.
SCRIPTED = [
    ("Harbor Lights", 200, +0.55), ("Ember Collective", 260, 0.0),
    ("Tidewater", 300, -0.20), ("Tidewater", 322, -0.25),
    ("Northwind", (END - START).days - 22, +0.30),
]


def _random_changes(rng, team_index):
    """Two random swaps for teams without scripted ones; spaced >= 90 days apart."""
    span = (END - START).days
    days = sorted(rng.choice(np.arange(70, span - 70), size=2, replace=False))
    if days[1] - days[0] < 90:
        days[1] = min(days[0] + 90, span - 60)
    return [(int(d), float(rng.choice([-0.3, -0.15, 0.0, 0.15, 0.3]))) for d in days]


def generate(seed=27):
    """Return (map_results_df, roster_changes_df) in the CSV import format."""
    rng = np.random.default_rng(seed)
    maps = list(LEAGUE_MAPS)
    scripted_teams = {t for t, _, _ in SCRIPTED}

    base, bias, changes, roster = {}, {}, {}, {}
    handle_pool = list(HANDLES) + [h + "_x" for h in HANDLES]     # enough unique handles
    rng.shuffle(handle_pool)
    for i, team in enumerate(TEAMS):
        base[team] = rng.normal(0, 0.25)
        bias[team] = dict(zip(maps, rng.normal(0, 0.30, size=len(maps))))
        roster[team] = [handle_pool.pop() for _ in range(5)]
        if team in scripted_teams:
            changes[team] = [(d, s) for t, d, s in SCRIPTED if t == team]
        else:
            changes[team] = _random_changes(rng, i)

    roster_rows, effective = [], {}
    for team, items in changes.items():
        effective[team] = []
        for d, delta in sorted(items):
            out = roster[team].pop(int(rng.integers(0, 5)))
            incoming = handle_pool.pop()
            roster[team].append(incoming)
            when = START + timedelta(days=d)
            roster_rows.append({"team": team, "changed_on": when.isoformat(),
                                "player_in": incoming, "player_out": out})
            effective[team].append((when, delta))

    def strength(team, day):
        return base[team] + sum(delta for when, delta in effective[team] if when <= day)

    def play_map(a, b, map_name, day):
        logit = (strength(a, day) + bias[a][map_name]) - (strength(b, day) + bias[b][map_name])
        p = 1 / (1 + np.exp(-0.6 * logit))
        ra = rb = 0
        while ra < 13 and rb < 13:
            if rng.random() < p:
                ra += 1
            else:
                rb += 1
            if ra == 12 and rb == 12:                       # overtime, simplified
                loser = int(rng.integers(12, 15))
                return (16, loser) if rng.random() < p else (loser, 16)
        return ra, rb

    rows, match_no, day = [], 0, START
    while day <= END:
        order = list(rng.permutation(TEAMS))
        for a, b in zip(order[0::2], order[1::2]):
            match_no += 1
            chosen = list(rng.permutation(maps)[:3])
            wins_a = wins_b = 0
            for map_name in chosen:
                if wins_a == 2 or wins_b == 2:
                    break
                sa, sb = play_map(a, b, map_name, day)
                wins_a, wins_b = wins_a + (sa > sb), wins_b + (sb > sa)
                rows.append({"match_id": f"M{match_no:05d}", "played_on": day.isoformat(),
                             "map_name": map_name, "team_a": a, "team_b": b,
                             "score_a": sa, "score_b": sb, "event": "Collegiate League"})
        day += timedelta(days=5)
    return pd.DataFrame(rows), pd.DataFrame(roster_rows)


def load_league(conn):
    """Insert the league through the normal CSV import path."""
    from cs2pm import importers
    maps_df, roster_df = generate()
    r1 = importers.import_maps_csv(conn, maps_df.to_csv(index=False).encode("utf-8"))
    r2 = importers.import_roster_csv(conn, roster_df.to_csv(index=False).encode("utf-8"))
    return r1, r2
