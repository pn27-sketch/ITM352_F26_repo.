import unittest

import pandas as pd

import config
from cs2pm import analysis, db
from tests import league
from tests.helpers import changes, long_rows


class StatisticsTests(unittest.TestCase):
    def test_wilson_with_no_data_is_uninformative(self):
        self.assertEqual(analysis.wilson_interval(0, 0), (0.0, 1.0))

    def test_wilson_known_value(self):          # 5 of 10 at 95% is about 23.7% to 76.3%
        lo, hi = analysis.wilson_interval(5, 10)
        self.assertAlmostEqual(lo, 0.237, places=3)
        self.assertAlmostEqual(hi, 0.763, places=3)

    def test_wilson_stays_inside_zero_and_one(self):
        lo, hi = analysis.wilson_interval(10, 10)
        self.assertGreaterEqual(lo, 0.0)
        self.assertLessEqual(hi, 1.0)

    def test_equal_rates_give_p_of_one(self):
        self.assertEqual(analysis.two_proportion_p(10, 20, 10, 20), 1.0)

    def test_p_value_none_without_data(self):
        self.assertIsNone(analysis.two_proportion_p(0, 0, 5, 10))

    def test_identical_all_win_samples_do_not_divide_by_zero(self):
        self.assertEqual(analysis.two_proportion_p(10, 10, 12, 12), 1.0)


class RosterImpactTests(unittest.TestCase):
    def build(self, before, after, team="Alpha"):
        """before/after are lists of 1/0; the change happens on the day after `before` ends."""
        df = long_rows(team, "Zed", "2026-01-01", before + after)
        change_day = (pd.Timestamp("2026-01-01") + pd.Timedelta(days=len(before))).date().isoformat()
        return df, change_day

    def test_clear_improvement_is_meaningful(self):
        df, day = self.build([1] * 10 + [0] * 10, [1] * 18 + [0] * 2)
        res = analysis.roster_impact(df, changes(("Alpha", day)), "Alpha", day)
        self.assertEqual(res["verdict"], "meaningful change")
        self.assertEqual(res["delta_win_rate_pct"], 40.0)
        self.assertEqual((res["before"]["n"], res["after"]["n"]), (20, 20))

    def test_tiny_after_sample_refuses_a_conclusion(self):
        df, day = self.build([1, 0] * 15, [1] * 5)       # perfect 5 maps after the swap
        res = analysis.roster_impact(df, changes(("Alpha", day)), "Alpha", day)
        self.assertEqual(res["verdict"], "insufficient data")
        self.assertTrue(any("At least" in f for f in res["flags"]))

    def test_no_change_in_results(self):
        df, day = self.build([1, 0] * 15, [1, 0] * 15)
        res = analysis.roster_impact(df, changes(("Alpha", day)), "Alpha", day)
        self.assertEqual(res["verdict"], "no clear change")

    def test_window_limits_each_side(self):
        df, day = self.build([1, 0] * 40, [1, 0] * 40)
        res = analysis.roster_impact(df, changes(("Alpha", day)), "Alpha", day, window=12)
        self.assertEqual((res["before"]["n"], res["after"]["n"]), (12, 12))

    def test_second_change_inside_window_is_flagged(self):
        df, day = self.build([1, 0] * 15, [1, 0] * 15)
        other = (pd.Timestamp(day) + pd.Timedelta(days=10)).date().isoformat()
        res = analysis.roster_impact(df, changes(("Alpha", day), ("Alpha", other)), "Alpha", day)
        self.assertTrue(any(other in f for f in res["flags"]))

    def test_other_teams_changes_do_not_trigger_overlap(self):
        df, day = self.build([1, 0] * 15, [1, 0] * 15)
        other = (pd.Timestamp(day) + pd.Timedelta(days=10)).date().isoformat()
        res = analysis.roster_impact(df, changes(("Alpha", day), ("Beta", other)), "Alpha", day)
        self.assertFalse(any("Another roster change" in f for f in res["flags"]))

    def test_no_maps_before_the_change(self):
        df, day = self.build([], [1] * 15)
        res = analysis.roster_impact(df, changes(("Alpha", day)), "Alpha", day)
        self.assertEqual(res["verdict"], "insufficient data")
        self.assertIsNone(res["delta_win_rate_pct"])


class ScoutingTests(unittest.TestCase):
    def setUp(self):
        # Us: always win Mirage, always lose Nuke. Them: the mirror image.
        parts = [long_rows("Us", "Them", "2026-01-01", [1] * 8, "Mirage", "A"),
                 long_rows("Us", "Them", "2026-02-01", [0] * 8, "Nuke", "B"),
                 long_rows("Them", "Us", "2026-01-01", [0] * 8, "Mirage", "C"),
                 long_rows("Them", "Us", "2026-02-01", [1] * 8, "Nuke", "D")]
        self.df = pd.concat(parts, ignore_index=True)

    def test_picks_and_bans_follow_the_edge(self):
        res = analysis.scouting(self.df, changes(), "Us", "Them")
        self.assertEqual(res["recommended_picks"][0], "Mirage")
        self.assertEqual(res["recommended_bans"][0], "Nuke")

    def test_head_to_head_counts(self):
        res = analysis.scouting(self.df, changes(), "Us", "Them")
        self.assertEqual(res["head_to_head"]["n"], 16)
        self.assertEqual(res["head_to_head"]["wins_a"], 8)

    def test_only_maps_after_latest_roster_change_are_used(self):
        res = analysis.scouting(self.df, changes(("Them", "2026-02-01")), "Us", "Them")
        self.assertEqual(res["b_form"]["n"], 8)               # Nuke block only
        self.assertEqual(res["b_form"]["since"], "2026-02-01")
        self.assertEqual(res["a_form"]["n"], 16)              # Us has no changes: everything counts

    def test_all_maps_mode_ignores_roster_changes(self):
        res = analysis.scouting(self.df, changes(("Them", "2026-02-01")), "Us", "Them",
                                since_last_change=False)
        self.assertEqual(res["b_form"]["n"], 16)

    def test_thin_data_after_change_is_flagged(self):
        res = analysis.scouting(self.df, changes(("Them", "2026-02-06")), "Us", "Them")
        self.assertTrue(any("unreliable" in f for f in res["flags"]))

    def test_edges_with_small_samples_are_marked(self):
        res = analysis.scouting(self.df, changes(("Them", "2026-02-06")), "Us", "Them")
        self.assertTrue(all(e["low_sample"] for e in res["map_edges"] if e["map"] not in ("Mirage", "Nuke")))

    def test_small_sample_is_shrunk_toward_even(self):
        tiny = pd.concat([long_rows("Us", "Them", "2026-01-01", [1, 1], "Mirage", "A"),
                          long_rows("Them", "Us", "2026-01-01", [0, 0], "Mirage", "B")], ignore_index=True)
        edge = [e for e in analysis.scouting(tiny, changes(), "Us", "Them")["map_edges"] if e["map"] == "Mirage"][0]
        self.assertLess(edge["edge_pts"], 100)     # 2-for-2 vs 0-for-2 must not read as a 100-point edge


class PlantedScenarioTests(unittest.TestCase):
    """Guards the planted scenarios so a change to the generator cannot silently break the tests."""

    @classmethod
    def setUpClass(cls):
        cls.conn = db.connect(":memory:")
        db.init_db(cls.conn)
        league.load_league(cls.conn)
        cls.long, cls.changes = analysis.load_long(cls.conn), analysis.load_changes(cls.conn)

    def impact(self, team, index=0):
        day = self.changes[self.changes["team"] == team].sort_values("changed_on").iloc[index]["changed_on"]
        return analysis.roster_impact(self.long, self.changes, team, day)

    def test_generator_is_deterministic(self):
        a, _ = league.generate()
        b, _ = league.generate()
        pd.testing.assert_frame_equal(a, b)

    def test_planted_improvement_is_detected(self):
        res = self.impact("Harbor Lights")
        self.assertEqual(res["verdict"], "meaningful change")
        self.assertGreater(res["delta_win_rate_pct"], 0)

    def test_planted_thin_sample_is_refused(self):
        self.assertEqual(self.impact("Northwind")["verdict"], "insufficient data")

    def test_planted_overlap_is_flagged(self):
        self.assertTrue(any("Another roster change" in f for f in self.impact("Tidewater")["flags"]))

    def test_league_does_not_change_when_the_map_pool_changes(self):
        """Adding a map to the pool must not alter the test league or its expected numbers."""
        self.assertEqual(set(self.long["map_name"]), set(league.LEAGUE_MAPS))
        self.assertEqual(len(self.long) // 2, 2666)
        self.assertNotIn("Cache", set(self.long["map_name"]))

    def test_a_pool_map_nobody_has_played_shows_zero_games_not_an_error(self):
        res = analysis.scouting(self.long, self.changes, "Harbor Lights", "Tidewater")
        cache = [e for e in res["map_edges"] if e["map"] == "Cache"][0]
        self.assertEqual((cache["a_n"], cache["b_n"], cache["edge_pts"], cache["low_sample"]), (0, 0, 0.0, True))
        self.assertNotIn("Cache", res["recommended_picks"] + res["recommended_bans"])

    def test_maps_with_no_games_have_no_win_rate_instead_of_nan(self):
        res = analysis.scouting(self.long, self.changes, "Harbor Lights", "Tidewater")
        cache = [e for e in res["map_edges"] if e["map"] == "Cache"][0]
        self.assertIsNone(cache["a_win_rate_pct"])
        self.assertIsNone(cache["b_win_rate_pct"])

    def test_every_league_map_is_in_the_configured_pool(self):
        self.assertTrue(set(self.long["map_name"]) <= set(config.MAP_POOL))


if __name__ == "__main__":
    unittest.main()
