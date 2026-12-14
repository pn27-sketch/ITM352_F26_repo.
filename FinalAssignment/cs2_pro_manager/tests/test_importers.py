import sqlite3
import unittest

from cs2pm import db, importers
from cs2pm.errors import ValidationError

HEADER = "match_id,played_on,map_name,team_a,team_b,score_a,score_b\n"


def csv(*rows):
    return (HEADER + "\n".join(rows) + "\n").encode()


class MapImportTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_db(self.conn)

    def test_valid_rows_are_inserted(self):
        r = importers.import_maps_csv(self.conn, csv("M1,2026-03-14,Mirage,Alpha,Beta,13,7",
                                                     "M1,2026-03-14,Nuke,Alpha,Beta,9,13"))
        self.assertEqual((r.rows_read, r.inserted, r.rejected), (2, 2, 0))
        self.assertEqual(db.counts(self.conn)["teams"], 2)

    def test_reimporting_the_same_file_adds_nothing(self):
        data = csv("M1,2026-03-14,Mirage,Alpha,Beta,13,7")
        importers.import_maps_csv(self.conn, data)
        r = importers.import_maps_csv(self.conn, data)
        self.assertEqual((r.inserted, r.duplicates), (0, 1))
        self.assertEqual(db.counts(self.conn)["maps"], 1)

    def test_bad_rows_are_rejected_with_line_numbers_and_good_rows_survive(self):
        r = importers.import_maps_csv(self.conn, csv(
            "M1,2026-03-14,Mirage,Alpha,Beta,13,7",        # line 2: good
            "M2,14/03/2026,Mirage,Alpha,Beta,13,7",        # line 3: bad date
            "M3,2026-03-14,Atlantis,Alpha,Beta,13,7",      # line 4: unknown map
            "M4,2026-03-14,Mirage,Alpha,Alpha,13,7",       # line 5: same team
            "M5,2026-03-14,Mirage,Alpha,Beta,13,13",       # line 6: draw
            "M6,2026-03-14,Mirage,Alpha,Beta,12,10",       # line 7: nobody reached 13
            "M7,2026-03-14,Mirage,Alpha,Beta,x,10"))       # line 8: score not a number
        self.assertEqual(r.inserted, 1)
        self.assertEqual(r.rejected, 6)
        self.assertTrue(r.errors[0].startswith("line 3"))
        self.assertTrue(r.errors[-1].startswith("line 8"))

    def test_map_names_are_case_insensitive_and_canonicalised(self):
        importers.import_maps_csv(self.conn, csv("M1,2026-03-14,dust2,Alpha,Beta,13,7"))
        self.assertEqual(self.conn.execute("SELECT map_name FROM map_results").fetchone()[0], "Dust2")

    def test_default_pools_match_the_current_veto_pool_and_keep_history_importable(self):
        import config
        active, history = config._DEFAULT_ACTIVE.split(","), config._DEFAULT_HISTORY.split(",")
        self.assertEqual(sorted(active), ["Ancient", "Anubis", "Cache", "Dust2", "Inferno", "Mirage", "Nuke"])
        self.assertNotIn("Overpass", active)                       # removed from Active Duty on 2026-07-08
        self.assertTrue({"Overpass", "Train"} <= set(history) and set(active) <= set(history))
        r = importers.import_maps_csv(self.conn, csv("M1,2026-03-14,cache,Alpha,Beta,13,7"))
        self.assertEqual((r.inserted, r.rejected), (1, 0))
        self.assertEqual(self.conn.execute("SELECT map_name FROM map_results").fetchone()[0], "Cache")

    def test_whitespace_in_team_names_is_normalised(self):
        importers.import_maps_csv(self.conn, csv("M1,2026-03-14,Mirage,  Alpha   Team ,Beta,13,7"))
        self.assertIn("Alpha Team", db.team_names(self.conn))

    def test_missing_required_column_is_a_validation_error(self):
        with self.assertRaises(ValidationError) as ctx:
            importers.import_maps_csv(self.conn, b"match_id,played_on\nM1,2026-03-14\n")
        self.assertIn("map_name", ctx.exception.message)

    def test_non_utf8_file_is_rejected(self):
        with self.assertRaises(ValidationError):
            importers.import_maps_csv(self.conn, b"\xff\xfe\x00bad")

    def test_empty_file_is_rejected(self):
        with self.assertRaises(ValidationError):
            importers.import_maps_csv(self.conn, b"")

    def test_byte_order_mark_from_excel_is_tolerated(self):
        r = importers.import_maps_csv(self.conn, b"\xef\xbb\xbf" + csv("M1,2026-03-14,Mirage,Alpha,Beta,13,7"))
        self.assertEqual(r.inserted, 1)


class RosterImportTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_db(self.conn)

    def test_in_only_and_out_only_rows_are_valid(self):
        r = importers.import_roster_csv(self.conn, b"team,changed_on,player_in,player_out\n"
                                                   b"Alpha,2026-03-14,kiro,\nAlpha,2026-04-01,,vex\n")
        self.assertEqual(r.inserted, 2)

    def test_row_with_neither_player_is_rejected(self):
        r = importers.import_roster_csv(self.conn, b"team,changed_on,player_in,player_out\nAlpha,2026-03-14,,\n")
        self.assertEqual((r.inserted, r.rejected), (0, 1))


class SchemaConstraintTests(unittest.TestCase):
    """The database itself must refuse bad data, even if the importer is bypassed."""

    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_db(self.conn)
        self.a, self.b = db.get_or_create_team(self.conn, "A"), db.get_or_create_team(self.conn, "B")

    def insert(self, a, b, sa, sb, day="2026-03-14"):
        return self.conn.execute(
            "INSERT INTO map_results(match_id, played_on, map_name, team_a_id, team_b_id, score_a, score_b)"
            " VALUES ('M','%s','Mirage',?,?,?,?)" % day, (a, b, sa, sb))

    def test_team_cannot_play_itself(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.insert(self.a, self.a, 13, 5)

    def test_draw_is_refused(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.insert(self.a, self.b, 13, 13)

    def test_negative_score_is_refused(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.insert(self.a, self.b, -1, 13)

    def test_impossible_date_is_refused(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.insert(self.a, self.b, 13, 5, day="2026-02-31")

    def test_unknown_team_is_refused_by_foreign_key(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.insert(self.a, 999, 13, 5)


class ExportTests(unittest.TestCase):
    def test_round_trip_and_formula_injection_guard(self):
        conn = db.connect(":memory:")
        db.init_db(conn)
        importers.import_maps_csv(conn, csv("M1,2026-03-14,Mirage,=SUM(A1),Beta,13,7"))
        out = importers.export_maps_csv(conn)
        self.assertIn("'=SUM(A1)", out)             # neutralised for spreadsheet programs
        self.assertTrue(out.startswith("match_id,played_on,map_name,team_a,team_b,score_a,score_b,event"))


if __name__ == "__main__":
    unittest.main()
