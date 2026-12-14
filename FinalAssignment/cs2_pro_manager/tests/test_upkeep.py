"""Team-name case handling, evidence gates for recommendations, assertions, backups and the CSV converter."""
import os
import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone

import pandas as pd

import config
import manage
from app import create_app
from cs2pm import analysis, charts, db, importers, report
from cs2pm.errors import ValidationError
from tests.helpers import changes, csrf_from, load_league, logged_in_client, long_rows

HEADER = "match_id,played_on,map_name,team_a,team_b,score_a,score_b\n"


def mem():
    conn = db.connect(":memory:")
    db.init_db(conn)
    return conn


class TeamNameCaseTests(unittest.TestCase):
    def test_same_team_in_different_capitalisation_is_one_team(self):
        conn = mem()
        data = (HEADER + "M1,2026-03-14,Mirage,MOUZ,G2,13,7\nM2,2026-03-15,Nuke,mouz,g2,13,9\nM3,2026-03-16,Dust2,Mouz,G2 ,13,4\n").encode()
        importers.import_maps_csv(conn, data)
        self.assertEqual(db.team_names(conn), ["G2", "MOUZ"])      # first spelling wins
        self.assertEqual(db.counts(conn)["maps"], 3)

    def test_database_refuses_a_case_variant_duplicate(self):
        conn = mem()
        conn.execute("INSERT INTO teams(name) VALUES ('MOUZ')")
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO teams(name) VALUES ('mouz')")

    def test_find_team_returns_the_stored_spelling(self):
        conn = mem()
        tid = db.get_or_create_team(conn, "Harbor Lights")
        self.assertEqual(db.find_team(conn, "hARBOR lIGHTS"), (tid, "Harbor Lights"))
        self.assertIsNone(db.find_team(conn, "Nobody"))

    def test_overlong_team_names_are_rejected_not_crashed(self):
        conn = mem()
        long_name = "T" * 81
        r = importers.import_maps_csv(conn, (HEADER + f"M1,2026-03-14,Mirage,{long_name},G2,13,7\n").encode())
        self.assertEqual((r.inserted, r.rejected), (0, 1))
        self.assertIn("at most 80", r.errors[0])
        r = importers.import_roster_csv(conn, f"team,changed_on,player_in,player_out\n{long_name},2026-03-14,a,\n".encode())
        self.assertEqual((r.inserted, r.rejected), (0, 1))


class DuplicateCleanupTests(unittest.TestCase):
    def old_database_with_duplicates(self):
        """Simulate a database made before names were case-insensitive."""
        conn = mem()
        conn.execute("DROP INDEX idx_teams_name_nocase")
        for name in ("MOUZ", "Mouz", "G2"):
            conn.execute("INSERT INTO teams(name) VALUES (?)", (name,))
        ids = {n: i for i, n in conn.execute("SELECT team_id, name FROM teams")}
        for i, (a, b) in enumerate([("MOUZ", "G2"), ("Mouz", "G2"), ("MOUZ", "Mouz")]):
            conn.execute("INSERT INTO map_results(match_id, played_on, map_name, team_a_id, team_b_id, score_a, score_b)"
                         " VALUES (?, '2026-03-14', 'Mirage', ?, ?, 13, 7)", (f"M{i}", ids[a], ids[b]))
        conn.execute("INSERT INTO roster_changes(team_id, changed_on, player_in, player_out, source) VALUES (?, '2026-03-01', 'x', '', 'csv')", (ids["MOUZ"],))
        conn.execute("INSERT INTO roster_changes(team_id, changed_on, player_in, player_out, source) VALUES (?, '2026-03-01', 'x', '', 'csv')", (ids["Mouz"],))
        conn.commit()
        return conn

    def test_app_still_starts_and_reports_the_problem(self):
        conn = self.old_database_with_duplicates()
        with self.assertLogs("cs2pm.db", level="WARNING") as logs:
            db.init_db(conn)
        self.assertIn("list-duplicate-teams", logs.output[0])
        self.assertEqual(db.find_name_duplicates(conn), [["MOUZ", "Mouz"]])

    def test_merge_moves_everything_and_removes_the_duplicate(self):
        conn = self.old_database_with_duplicates()
        kept, dropped = db.merge_teams(conn, "mouz", "Mouz")        # "mouz" resolves to MOUZ; "Mouz" is matched exactly
        self.assertEqual((kept, dropped), ("MOUZ", "Mouz"))
        self.assertEqual(db.team_names(conn), ["G2", "MOUZ"])
        self.assertEqual(db.counts(conn)["maps"], 2)                # the MOUZ-vs-Mouz map would be a self-match, so it goes
        self.assertEqual(db.counts(conn)["roster_changes"], 1)      # the identical change collapsed
        self.assertEqual(db.find_name_duplicates(conn), [])
        db.init_db(conn)                                            # the unique index can now be built

    def test_merge_rejects_unknown_or_identical_teams(self):
        conn = mem()
        db.get_or_create_team(conn, "A")
        for args in (("A", "Nobody"), ("A", "a")):
            with self.assertRaises(ValidationError):
                db.merge_teams(conn, *args)


class BackupTests(unittest.TestCase):
    def test_backup_is_a_complete_private_copy(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "live.db")
            with closing(db.connect(src)) as conn:
                db.init_db(conn)
                db.get_or_create_team(conn, "A")
                conn.commit()
            dest = db.backup_database(src, os.path.join(d, "backups"), now=datetime(2026, 12, 8, 12, 30, tzinfo=timezone.utc))
            self.assertEqual(dest.name, "cs2pm-20261208-123000.db")
            with closing(db.connect(dest)) as copy:
                self.assertEqual(db.team_names(copy), ["A"])
            if os.name == "posix":
                self.assertEqual(os.stat(dest).st_mode & 0o077, 0)


class ConverterTests(unittest.TestCase):
    COLS = {"played_on": "Date", "map_name": "Map", "team_a": "T1", "team_b": "T2", "score_a": "S1", "score_b": "S2"}

    def source(self):
        return pd.DataFrame({"Date": ["14/03/2026", "15/03/2026", "not a date", "16/03/2026"],
                             "Map": ["mirage", "NUKE", "Dust2", "Inferno"], "T1": ["A", "A", "A", ""],
                             "T2": ["B", "B", "B", "B"], "S1": ["13", "9", "13", "13"], "S2": ["7", "13", "4", "2"]})

    def test_converts_columns_dates_and_builds_unique_match_ids(self):
        out, dropped = importers.convert_map_csv(self.source(), self.COLS, date_format="%d/%m/%Y")
        self.assertEqual(dropped, 2)                                   # unreadable date, empty team
        self.assertEqual(list(out.columns), importers.MAP_COLUMNS + ["event"])
        self.assertEqual(list(out["played_on"]), ["2026-03-14", "2026-03-15"])
        self.assertEqual(len(set(out["match_id"])), 2)

    def test_output_imports_cleanly(self):
        out, _ = importers.convert_map_csv(self.source(), self.COLS, date_format="%d/%m/%Y")
        r = importers.import_maps_csv(mem(), out.to_csv(index=False).encode())
        self.assertEqual((r.inserted, r.rejected), (2, 0))

    def test_uses_a_real_match_id_column_when_given(self):
        src = self.source().assign(ID=["m1", "m2", "m3", "m4"])
        out, _ = importers.convert_map_csv(src, {**self.COLS, "match_id": "ID"}, date_format="%d/%m/%Y")
        self.assertEqual(list(out["match_id"]), ["m1", "m2"])

    def test_missing_mapping_or_column_gives_a_helpful_error(self):
        with self.assertRaises(ValidationError) as ctx:
            importers.convert_map_csv(self.source(), {"played_on": "Date"})
        self.assertIn("map_name", ctx.exception.message)
        with self.assertRaises(ValidationError) as ctx:
            importers.convert_map_csv(self.source(), {**self.COLS, "team_a": "Nope"})
        self.assertIn("Nope", ctx.exception.message)
        self.assertIn("T1", ctx.exception.details["available"])


class CliUpkeepTests(unittest.TestCase):
    def test_commands_work_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "cli.db")
            with closing(db.connect(path)) as conn:
                db.init_db(conn)
                importers.import_maps_csv(conn, (HEADER + "M1,2026-03-14,Mirage,MOUZ,G2,13,7\n").encode())
            self.assertEqual(manage.run(["list-duplicate-teams"], path=path), 0)
            self.assertEqual(manage.run(["merge-teams", "MOUZ", "G2"], path=path), 0)
            self.assertEqual(manage.run(["merge-teams", "MOUZ", "Nobody"], path=path), 1)
            src, out = os.path.join(d, "in.csv"), os.path.join(d, "out.csv")
            pd.DataFrame({"d": ["2026-03-14"], "m": ["Mirage"], "a": ["X"], "b": ["Y"], "sa": ["13"], "sb": ["5"]}).to_csv(src, index=False)
            self.assertEqual(manage.run(["convert-csv", src, out, "--played-on", "d", "--map-name", "m", "--team-a", "a",
                                         "--team-b", "b", "--score-a", "sa", "--score-b", "sb"], path=path), 0)
            with open(out) as fh:
                self.assertIn("2026-03-14", fh.read())
            self.assertEqual(manage.run(["convert-csv", d + "/missing.csv", out, "--played-on", "d"], path=path), 1)


class RecommendationGateTests(unittest.TestCase):
    def frame(self, us_maps, them_maps):
        parts = [long_rows("Us", "Them", "2026-01-01", [1] * us_maps, "Mirage", "A"),
                 long_rows("Them", "Us", "2026-01-01", [0] * us_maps, "Mirage", "B")]
        extra = them_maps - us_maps
        if extra > 0:
            parts.append(long_rows("Them", "Else", "2026-02-01", [1] * extra, "Nuke", "C"))
        return pd.concat(parts, ignore_index=True)

    def test_no_recommendation_when_a_team_has_too_few_maps(self):
        res = analysis.scouting(self.frame(6, 6), changes(), "Us", "Them")
        self.assertFalse(res["recommendation"]["available"])
        self.assertEqual((res["recommended_picks"], res["recommended_bans"]), ([], []))
        self.assertIn("Us has 6 maps", res["recommendation"]["reason"])
        self.assertIn("Them has 6 maps", res["recommendation"]["reason"])

    def test_thin_maps_are_never_recommended_even_with_enough_total_maps(self):
        res = analysis.scouting(self.frame(12, 12), changes(), "Us", "Them")
        self.assertTrue(res["recommendation"]["available"])
        self.assertEqual(res["recommended_picks"], ["Mirage"])        # 12 games each: eligible
        res = analysis.scouting(self.frame(12, 12), changes(), "Us", "Them")
        thin = [e for e in res["map_edges"] if e["low_sample"] and e["edge_pts"] != 0]
        self.assertTrue(all(e["map"] not in res["recommended_picks"] + res["recommended_bans"] for e in thin))

    def test_when_nothing_qualifies_the_reason_says_so(self):
        # Both teams have 10+ maps, but only on maps the other team never played.
        parts = [long_rows("Us", "X", "2026-01-01", [1] * 12, "Mirage", "A"), long_rows("Them", "Y", "2026-01-01", [1] * 12, "Nuke", "B")]
        res = analysis.scouting(pd.concat(parts, ignore_index=True), changes(), "Us", "Them")
        self.assertTrue(res["recommendation"]["available"])
        self.assertEqual(res["recommended_picks"] + res["recommended_bans"], [])
        self.assertIn("nothing is recommended", res["recommendation"]["reason"])

    def test_report_explains_a_missing_recommendation_and_still_verifies(self):
        res = analysis.scouting(self.frame(6, 6), changes(), "Us", "Them")
        rep = report.generate_report(res, use_llm=False)
        self.assertIn("Not enough data to recommend", rep.text)
        self.assertTrue(rep.verification.ok, rep.verification.unverified)


class ActivePoolTests(unittest.TestCase):
    """Veto suggestions may only use maps that are in play, but old results on retired maps must still count."""

    def test_retired_map_is_never_charted_or_recommended_but_still_counts_in_form(self):
        parts = [long_rows("Us", "Them", "2026-01-01", [1] * 14, "Overpass", "A"), long_rows("Them", "Us", "2026-01-01", [0] * 14, "Overpass", "B"),
                 long_rows("Us", "Them", "2026-02-01", [1] * 14, "Nuke", "C"), long_rows("Them", "Us", "2026-02-01", [0] * 14, "Nuke", "D")]
        res = analysis.scouting(pd.concat(parts, ignore_index=True), changes(), "Us", "Them")
        self.assertNotIn("Overpass", [e["map"] for e in res["map_edges"]])
        self.assertEqual(res["recommended_picks"], ["Nuke"])
        self.assertEqual(res["a_form"]["n"], 28)                      # the Overpass results still count towards form

    def test_team_page_lists_retired_maps_after_the_active_ones(self):
        df = long_rows("Us", "Them", "2026-01-01", [1, 0, 1], "Overpass")
        maps = list(analysis.map_breakdown(df, retired=True)["map_name"])
        self.assertEqual(maps[:7], list(config.ACTIVE_POOL))
        self.assertEqual(maps[7:], ["Overpass"])
        self.assertNotIn("Overpass", list(analysis.map_breakdown(df)["map_name"]))

    def test_every_active_map_is_importable(self):
        self.assertTrue(set(config.ACTIVE_POOL) <= set(config.MAP_POOL))


class AssertionTests(unittest.TestCase):
    """Internal invariants fail loudly instead of producing a plausible wrong number."""

    def test_impossible_counts_are_caught(self):
        with self.assertRaises(AssertionError):
            analysis.wilson_interval(6, 5)
        with self.assertRaises(AssertionError):
            analysis.two_proportion_p(6, 5, 1, 5)

    def test_bad_window_and_bad_win_flags_are_caught(self):
        df = long_rows("A", "B", "2026-01-01", [1, 0, 1])
        with self.assertRaises(AssertionError):
            analysis.roster_impact(df, changes(), "A", "2026-01-02", window=0)
        with self.assertRaises(AssertionError):
            analysis.summarize(df.assign(won=[1, 2, 0]))

    def test_charts_no_longer_take_an_unused_title(self):
        self.assertIsInstance(charts.form_chart(pd.DataFrame({"played_on": [], "rolling_win_pct": []}), []), str)


class WebCaseInsensitivityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.app = create_app({"DB_PATH": os.path.join(cls.dir.name, "t.db"), "TESTING": True, "SECRET_KEY": "k"})
        load_league(cls.app)
        cls.client = logged_in_client(cls.app)

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def test_urls_work_in_any_capitalisation_and_show_the_stored_spelling(self):
        r = self.client.get("/scout?team_a=harbor+lights&team_b=TIDEWATER")
        html = r.get_data(as_text=True)
        self.assertEqual(r.status_code, 200)
        self.assertIn("Map veto suggestion for Harbor Lights", html)
        self.assertEqual(self.client.get("/team?name=harbor+LIGHTS").status_code, 200)
        self.assertEqual(self.client.get("/impact?team=tidewater").status_code, 200)

    def test_report_form_accepts_any_capitalisation(self):
        token = csrf_from(self.client.get("/data").get_data(as_text=True))
        r = self.client.post("/report", data={"csrf_token": token, "kind": "scout", "team_a": "harbor lights",
                                              "team_b": "tidewater", "scope": "latest"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("Every number matched", r.get_data(as_text=True))

    def test_scout_page_shows_not_enough_data_instead_of_a_guess(self):
        html = self.client.get("/scout?team_a=Harbor+Lights&team_b=Northwind").get_data(as_text=True)
        self.assertIn("Not enough data to recommend picks or bans", html)
        self.assertNotIn("Pick:", html)


if __name__ == "__main__":
    unittest.main()
