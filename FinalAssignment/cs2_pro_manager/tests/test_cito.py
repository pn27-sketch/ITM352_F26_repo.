"""Cito API integration tests. A fake session replays responses shaped like Cito's documented ones."""
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import requests

from app import create_app
from tests.helpers import logged_in_client
from cs2pm import cito, db
from cs2pm.errors import BudgetReachedError, ExternalApiError, NotConfiguredError, ValidationError

FIX = Path(__file__).parent / "fixtures"
load = lambda name: json.loads((FIX / name).read_text())
SECRET = "sk-test-SECRET-123"


class Resp:
    def __init__(self, payload=None, status=200, headers=None, raw=b""):
        self.status_code, self._payload, self.headers = status, payload, headers or {}
        self.content = json.dumps(payload).encode() if payload is not None else raw

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class FakeSession:
    """Routes by URL path. A route value may be a Resp, a list of Resps (served in order), or an exception."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url, params=None, headers=None, timeout=None):
        path = url.split("/api/v1", 1)[1]
        self.calls.append({"path": path, "params": params, "headers": headers, "timeout": timeout})
        r = self.routes[path]
        if isinstance(r, list):
            r = r.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def past_route(page=None):
    return Resp(page or load("cito_past.json"), headers={"X-Cito-Credits-Remaining": "480"})


class MapperTests(unittest.TestCase):
    def setUp(self):
        self.matches = {m["id"]: m for m in load("cito_past.json")["data"]}

    def test_played_maps_become_rows_and_unplayed_maps_are_skipped(self):
        rows, skipped = cito.match_to_rows(self.matches["cs2-match-2399854"], self.matches["cs2-match-2399854"]["maps"])
        self.assertEqual([(r["map_name"], r["score_a"], r["score_b"]) for r in rows], [("Nuke", 13, 7), ("Ancient", 14, 16)])
        self.assertEqual(skipped, 1)
        self.assertEqual(rows[0]["played_on"], "2026-11-11")
        self.assertEqual((rows[0]["team_a"], rows[0]["team_b"]), ("MOUZ", "G2"))

    def test_forfeited_maps_are_excluded_and_nested_score_shape_is_accepted(self):
        m = self.matches["cs2-match-2400500"]
        rows, skipped = cito.match_to_rows(m, m["maps"])
        self.assertEqual([(r["map_name"], r["score_a"], r["score_b"]) for r in rows], [("Cache", 13, 9), ("Train", 13, 5)])
        self.assertEqual(skipped, 1)

    def test_transfers_map_to_in_and_out_rows_and_ignore_no_team_and_undated(self):
        rows = cito.transfers_to_rows(load("cito_transfers.json")["data"]["transfers"])
        got = {(r["team"], r["changed_on"], r["player_in"], r["player_out"]) for r in rows}
        self.assertEqual(got, {("UPGRADE", "2026-11-09", "", "DAN9ARMATURA"),
                               ("Diamant", "2026-11-11", "excien", ""),
                               ("ex-UPGRADE", "2026-11-11", "synyx", ""),
                               ("Butterfly", "2026-11-11", "", "synyx")})

    def test_roster_change_events_map_join_and_leave(self):
        rows = cito.roster_changes_to_rows([
            {"changeType": "join", "teamName": "Diamant", "playerName": "excien", "effectiveAt": "2026-11-11T12:44:24Z"},
            {"changeType": "leave", "teamName": "Diamant", "playerName": "old", "effectiveAt": "2026-11-10T01:00:00Z"},
            {"changeType": "mystery", "teamName": "Diamant", "playerName": "x", "effectiveAt": "2026-11-10T01:00:00Z"}])
        self.assertEqual([(r["player_in"], r["player_out"]) for r in rows], [("excien", ""), ("", "old")])


class ClientTests(unittest.TestCase):
    def client(self, routes, **kw):
        session = FakeSession(routes)
        return cito.CitoClient(api_key=SECRET, session=session, **kw), session

    def test_missing_key_is_a_configuration_error(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CITO_API_KEY", None)
            with self.assertRaises(NotConfiguredError):
                cito.CitoClient()

    def test_key_goes_only_in_the_header_and_never_in_repr_or_errors(self):
        c, s = self.client({"/x": Resp({"error": {"code": "BAD"}}, status=401)})
        with self.assertRaises(ExternalApiError) as ctx:
            c.get("/x")
        self.assertEqual(s.calls[0]["headers"]["x-api-key"], SECRET)
        self.assertNotIn(SECRET, ctx.exception.message)
        self.assertNotIn(SECRET, repr(c))
        self.assertNotIn(SECRET, str(s.calls[0]["params"]))

    def test_every_request_has_a_timeout(self):
        c, s = self.client({"/x": Resp({"success": True, "data": []})})
        c.get("/x")
        self.assertIsNotNone(s.calls[0]["timeout"])

    def test_status_codes_give_helpful_messages(self):
        for status, words in ((401, "key was rejected"), (403, "does not include"), (429, "limit")):
            c, _ = self.client({"/x": Resp({"error": {"code": "E"}}, status=status)})
            with self.assertRaises(ExternalApiError) as ctx:
                c.get("/x")
            self.assertIn(words, ctx.exception.message)
            self.assertEqual(ctx.exception.details["status"], status)

    def test_network_failure_becomes_api_error(self):
        c, _ = self.client({"/x": requests.ConnectionError("dns")})
        with self.assertRaises(ExternalApiError):
            c.get("/x")

    def test_non_json_and_failure_envelopes_are_rejected(self):
        for resp in (Resp(raw=b"<html>"), Resp({"success": False})):
            c, _ = self.client({"/x": resp})
            with self.assertRaises(ExternalApiError):
                c.get("/x")

    def test_request_budget_is_enforced(self):
        c, _ = self.client({"/x": [Resp({"success": True}), Resp({"success": True})]}, max_requests=1)
        c.get("/x")
        with self.assertRaises(BudgetReachedError):
            c.get("/x")
        self.assertEqual(c.requests_made, 1)

    def test_credit_header_is_captured(self):
        c, _ = self.client({"/x": Resp({"success": True}, headers={"X-Cito-Credits-Remaining": "480"})})
        c.get("/x")
        self.assertEqual(c.credits_remaining, 480)

    def test_pagination_follows_hasNext_and_respects_max_pages(self):
        pages = [Resp({"success": True, "data": [1], "meta": {"hasNext": True}}),
                 Resp({"success": True, "data": [2], "meta": {"hasNext": True}}),
                 Resp({"success": True, "data": [3], "meta": {"hasNext": False}})]
        c, s = self.client({"/list": pages})
        self.assertEqual(list(c.pages("/list", {}, lambda b: b["data"], max_pages=2)), [1, 2])
        self.assertEqual([call["params"]["page"] for call in s.calls], [1, 2])


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_db(self.conn)

    def run_sync(self, routes, teams=("mouz",), budget=25, roster=True):
        session = FakeSession(routes)
        client = cito.CitoClient(api_key=SECRET, session=session, max_requests=budget)
        return cito.sync(self.conn, client, list(teams), 30, include_roster=roster), session

    def standard_routes(self):
        return {"/cs2/matches/past": past_route(),
                "/cs2/matches/cs2-match-2400331/maps": Resp(load("cito_maps_2400331.json")),
                "/cs2/transfers": Resp(load("cito_transfers.json"))}

    def test_full_sync_stores_maps_and_roster_changes(self):
        report, session = self.run_sync(self.standard_routes())
        maps = self.conn.execute("SELECT map_name FROM map_results ORDER BY map_name").fetchall()
        # 2 from match 1, 2 via the maps endpoint, Cache from match 3; Train is rejected (not in the default pool)
        self.assertEqual({m[0] for m in maps}, {"Nuke", "Ancient", "Inferno", "Overpass", "Cache"})
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM roster_changes WHERE source='api'").fetchone()[0], 4)
        self.assertEqual(report.credits_remaining, 480)
        self.assertEqual(report.requests_used, 3)       # list + 1 detail fetch + transfers

    def test_upcoming_matches_are_never_stored(self):
        self.run_sync(self.standard_routes())
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM map_results WHERE match_id='cs2-match-2400600'").fetchone()[0], 0)

    def test_unknown_map_is_reported_with_the_fix(self):
        report, _ = self.run_sync(self.standard_routes())
        self.assertTrue(any("Train" in n and "CS2PM_MAP_POOL" in n for n in report.notes))
        self.assertFalse(any("Cache" in n for n in report.notes))

    def test_syncing_twice_does_not_duplicate(self):
        self.run_sync(self.standard_routes())
        report, _ = self.run_sync(self.standard_routes())
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM map_results").fetchone()[0], 5)
        self.assertEqual(report.results[0].inserted, 0)

    def test_tiny_budget_imports_what_it_has_and_says_so(self):
        report, session = self.run_sync(self.standard_routes(), budget=1, roster=False)
        self.assertEqual(session.calls[0]["path"], "/cs2/matches/past")
        self.assertEqual(len(session.calls), 1)
        self.assertTrue(any("budget" in n for n in report.notes))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM map_results").fetchone()[0], 3)   # only matches whose maps are in the list

    def test_roster_can_be_skipped_to_save_requests(self):
        _, session = self.run_sync(self.standard_routes(), roster=False)
        self.assertNotIn("/cs2/transfers", [c["path"] for c in session.calls])

    def test_each_team_gets_its_own_request_and_matches_are_not_double_counted(self):
        _, session = self.run_sync(self.standard_routes(), teams=("mouz", "g2"), roster=False)
        past = [c for c in session.calls if c["path"] == "/cs2/matches/past"]
        self.assertEqual([c["params"]["team"] for c in past], ["mouz", "g2"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM map_results").fetchone()[0], 5)

    def test_api_failure_reports_requests_used_and_imports_nothing_partial(self):
        routes = {"/cs2/matches/past": Resp({"error": {"code": "HISTORICAL_ARCHIVE_CAP_EXCEEDED"}}, status=429)}
        with self.assertRaises(ExternalApiError) as ctx:
            self.run_sync(routes, roster=False)
        self.assertIn("HISTORICAL_ARCHIVE_CAP_EXCEEDED", ctx.exception.message)
        self.assertIn("1 requests were used", ctx.exception.message)

    def test_team_list_validation(self):
        self.assertEqual(cito.parse_team_list("vitality, mouz\ng2"), ["vitality", "mouz", "g2"])
        for bad in ("", " , ", "a/b", "x?y=1", "<script>", "t" * 61, ",".join(f"t{i}" for i in range(9))):
            with self.assertRaises(ValidationError):
                cito.parse_team_list(bad)

    def test_match_id_is_checked_before_use_in_a_url_path(self):
        payload = {"success": True, "data": [{"id": "../../admin", "status": "completed", "team1Name": "A", "team2Name": "B"}],
                   "meta": {"hasNext": False}}
        report, session = self.run_sync({"/cs2/matches/past": Resp(payload)}, roster=False)
        self.assertEqual([c["path"] for c in session.calls], ["/cs2/matches/past"])


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.routes = {"/cs2/matches/past": past_route(), "/cs2/matches/cs2-match-2400331/maps": Resp(load("cito_maps_2400331.json")),
                       "/cs2/transfers": Resp(load("cito_transfers.json"))}
        self.app = create_app({"DB_PATH": os.path.join(self.dir.name, "t.db"), "TESTING": True, "SECRET_KEY": "k",
                               "CITO_SESSION": FakeSession(self.routes)})
        self.client = logged_in_client(self.app)
        self.env = mock.patch.dict(os.environ, {"CITO_API_KEY": SECRET})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def token(self):
        html = self.client.get("/data").get_data(as_text=True)
        return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)

    def sync(self, **fields):
        data = {"csrf_token": self.token(), "teams": "mouz", "days": "30", "max_requests": "25", "roster": "yes", **fields}
        return self.client.post("/data/cito", data=data)

    def test_form_appears_only_when_a_key_is_configured(self):
        self.assertIn("Sync from Cito", self.client.get("/data").get_data(as_text=True))
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CITO_API_KEY")
            html = self.client.get("/data").get_data(as_text=True)
        self.assertIn("CITO_API_KEY", html)
        self.assertNotIn("Sync from Cito", html)

    def test_successful_sync_shows_counts_and_credits_and_never_the_key(self):
        r = self.sync()
        html = r.get_data(as_text=True)
        self.assertEqual(r.status_code, 200)
        self.assertIn("480 credits left", html)
        self.assertIn("Used 3 API requests", html)
        self.assertNotIn(SECRET, html)

    def test_bad_inputs_show_errors_on_the_page(self):
        for fields in ({"teams": "a/b"}, {"teams": ""}, {"days": "500"}, {"max_requests": "0"}, {"days": "x"}):
            r = self.sync(**fields)
            self.assertEqual(r.status_code, 400, fields)

    def test_post_without_csrf_is_rejected(self):
        self.assertEqual(self.client.post("/data/cito", data={"teams": "mouz"}).status_code, 400)

    def test_api_error_is_shown_without_a_stack_trace(self):
        self.routes["/cs2/matches/past"] = Resp({"error": {"code": "BAD"}}, status=401)
        r = self.sync()
        html = r.get_data(as_text=True)
        self.assertEqual(r.status_code, 502)
        self.assertIn("key was rejected", html)
        self.assertNotIn("Traceback", html)

    def test_synced_data_feeds_the_analysis_pages(self):
        self.sync()
        self.assertEqual(self.client.get("/team?name=MOUZ").status_code, 200)


if __name__ == "__main__":
    unittest.main()
