import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import config
from cs2pm import db, scraper
from cs2pm.errors import NotConfiguredError, ScraperError, ValidationError

FIXTURE = (Path(__file__).parent / "fixtures" / "transfers_fixture.html").read_text()


class FakeResponse:
    def __init__(self, status=200, payload=None, size=100):
        self.status_code, self._payload, self.content = status, payload, b"x" * size

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


class FakeSession:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.calls = response, error, []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if self.error:
            raise self.error
        return self.response


def ok_response():
    return FakeResponse(payload={"parse": {"text": {"*": FIXTURE}}})


class ParserTests(unittest.TestCase):
    def test_parses_signings_and_departures_for_the_team(self):
        rows = scraper.parse_transfers(FIXTURE, "Northwind")
        self.assertEqual([(r["changed_on"], r["player_in"], r["player_out"]) for r in rows],
                         [("2026-03-14", "kiro", ""), ("2026-03-14", "", "slate"), ("2026-06-20", "", "juno")])

    def test_rows_without_a_real_date_and_other_teams_are_skipped(self):
        self.assertEqual(scraper.parse_transfers(FIXTURE, "Nobody United"), [])

    def test_team_match_ignores_case(self):
        self.assertEqual(len(scraper.parse_transfers(FIXTURE, "northwind")), 3)

    def test_garbage_html_yields_nothing_instead_of_crashing(self):
        self.assertEqual(scraper.parse_transfers("<<<not html", "Northwind"), [])


class FetchTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_db(self.conn)
        self._contact, self._last = config.SCRAPER_CONTACT, scraper._last_request_at
        config.SCRAPER_CONTACT = "student@example.edu"
        scraper._last_request_at = None

    def tearDown(self):
        config.SCRAPER_CONTACT, scraper._last_request_at = self._contact, self._last

    def test_refuses_to_run_without_a_contact_address(self):
        config.SCRAPER_CONTACT = None
        with self.assertRaises(NotConfiguredError):
            scraper.fetch_page_html(self.conn, "Northwind", session=FakeSession(ok_response()))

    def test_user_agent_identifies_the_project_and_contact(self):
        session = FakeSession(ok_response())
        scraper.fetch_page_html(self.conn, "Northwind", session=session)
        ua = session.calls[0][1]["headers"]["User-Agent"]
        self.assertIn("student@example.edu", ua)
        self.assertEqual(session.calls[0][1]["timeout"], config.SCRAPE_TIMEOUT_SECONDS)

    def test_page_title_with_path_or_url_characters_is_rejected(self):
        for bad in ("../etc/passwd", "http://evil.example", "a/b", "", "x" * 200, "name?action=edit"):
            with self.assertRaises(ValidationError):
                scraper.fetch_page_html(self.conn, bad, session=FakeSession(ok_response()))

    def test_second_call_is_served_from_cache_without_network(self):
        scraper.fetch_page_html(self.conn, "Northwind", session=FakeSession(ok_response()))
        boom = FakeSession(error=AssertionError("network must not be used"))
        self.assertEqual(scraper.fetch_page_html(self.conn, "Northwind", session=boom), FIXTURE)

    def test_stale_cache_is_refreshed(self):
        old = datetime.now(timezone.utc) - timedelta(hours=config.SCRAPE_CACHE_TTL_HOURS + 1)
        scraper.fetch_page_html(self.conn, "Northwind", session=FakeSession(ok_response()), now=old)
        scraper._last_request_at = None
        fresh = FakeSession(ok_response())
        scraper.fetch_page_html(self.conn, "Northwind", session=fresh)
        self.assertEqual(len(fresh.calls), 1)

    def test_rate_limit_refuses_instead_of_sleeping(self):
        scraper.fetch_page_html(self.conn, "Team_A", session=FakeSession(ok_response()))
        with self.assertRaises(ScraperError) as ctx:
            scraper.fetch_page_html(self.conn, "Team_B", session=FakeSession(ok_response()))
        self.assertIn("retry_after_seconds", ctx.exception.details)

    def test_http_errors_become_scraper_errors(self):
        for status in (429, 403, 500):
            scraper._last_request_at = None
            with self.assertRaises(ScraperError):
                scraper.fetch_page_html(self.conn, "Northwind", session=FakeSession(FakeResponse(status)))

    def test_network_failure_becomes_scraper_error(self):
        import requests
        with self.assertRaises(ScraperError):
            scraper.fetch_page_html(self.conn, "Northwind", session=FakeSession(error=requests.ConnectionError()))

    def test_unexpected_json_shape_becomes_scraper_error(self):
        with self.assertRaises(ScraperError):
            scraper.fetch_page_html(self.conn, "Northwind",
                                    session=FakeSession(FakeResponse(payload={"error": "missingtitle"})))

    def test_oversized_response_is_discarded(self):
        with self.assertRaises(ScraperError):
            scraper.fetch_page_html(self.conn, "Northwind",
                                    session=FakeSession(FakeResponse(payload={"parse": {}}, size=config.SCRAPE_MAX_BYTES + 1)))

    def test_scrape_team_stores_roster_changes_marked_as_scraped(self):
        result = scraper.scrape_team(self.conn, "Northwind", "Northwind", session=FakeSession(ok_response()))
        self.assertEqual(result.inserted, 3)
        sources = {r[0] for r in self.conn.execute("SELECT source FROM roster_changes")}
        self.assertEqual(sources, {"scrape"})

    def test_page_with_no_matching_rows_explains_what_to_check(self):
        with self.assertRaises(ScraperError) as ctx:
            scraper.scrape_team(self.conn, "Nobody United", "Nobody_United", session=FakeSession(ok_response()))
        self.assertIn("parse_transfers", ctx.exception.message)


if __name__ == "__main__":
    unittest.main()
