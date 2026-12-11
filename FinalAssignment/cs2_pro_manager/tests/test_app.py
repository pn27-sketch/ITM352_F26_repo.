"""End-to-end tests through the Flask test client against a real temporary SQLite file."""
import io
import os
import re
import tempfile
import unittest

from app import create_app
from tests.helpers import load_league, logged_in_client

MAPS_HEADER = b"match_id,played_on,map_name,team_a,team_b,score_a,score_b\n"


class AppTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.app = create_app({"DB_PATH": os.path.join(cls.dir.name, "t.db"), "TESTING": True, "SECRET_KEY": "test-key"})
        cls.client = logged_in_client(cls.app)
        cls.token = cls.csrf()
        load_league(cls.app)

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    @classmethod
    def csrf(cls):
        html = cls.client.get("/data").get_data(as_text=True)
        return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)

    @classmethod
    def post(cls, url, data=None, **kw):
        return cls.client.post(url, data={"csrf_token": cls.token, **(data or {})}, **kw)

    def text(self, url):
        r = self.client.get(url)
        return r.status_code, r.get_data(as_text=True)


class PageTests(AppTestCase):
    def test_main_pages_render(self):
        for url in ("/", "/team", "/team?name=Harbor+Lights", "/impact", "/scout", "/data"):
            self.assertEqual(self.text(url)[0], 200, url)

    def test_impact_page_shows_verdict_and_charts(self):
        status, html = self.text("/impact?team=Harbor+Lights&date=2025-07-25")
        self.assertEqual(status, 200)
        self.assertIn("meaningful change", html)
        self.assertEqual(html.count("data:image/png;base64"), 2)

    def test_thin_sample_page_says_insufficient_data(self):
        northwind = re.search(r"Northwind,(\d{4}-\d{2}-\d{2})", self.client.get("/export/roster.csv").get_data(as_text=True))
        _, html = self.text(f"/impact?team=Northwind&date={northwind.group(1)}")
        self.assertIn("insufficient data", html)

    def test_no_page_ever_shows_nan(self):
        """A map nobody has played must read 'n/a', never 'nan%'."""
        for url in ("/scout?team_a=Harbor+Lights&team_b=Tidewater", "/team?name=Harbor+Lights", "/team", "/", "/data"):
            html = self.text(url)[1].lower()
            self.assertNotIn("nan%", html, url)
            self.assertNotIn(">nan<", html, url)
        self.assertIn("n/a", self.text("/team?name=Harbor+Lights")[1])

    def test_pages_do_not_use_inline_styles_that_the_csp_would_block(self):
        for url in ("/", "/team", "/team?name=Harbor+Lights", "/impact?team=Harbor+Lights&date=2025-07-25",
                    "/scout?team_a=Harbor+Lights&team_b=Tidewater", "/data", "/login"):
            self.assertNotIn(' style="', self.text(url)[1], url)

    def test_scout_page_gives_picks_and_bans(self):
        _, html = self.text("/scout?team_a=Harbor+Lights&team_b=Tidewater")
        self.assertIn("Pick:", html)
        self.assertIn("Ban:", html)


class ValidationTests(AppTestCase):
    def code(self, url):
        return self.client.get(url).status_code

    def test_unknown_team_is_404(self):
        self.assertEqual(self.code("/impact?team=Nope"), 404)

    def test_same_team_twice_is_400(self):
        self.assertEqual(self.code("/scout?team_a=Harbor+Lights&team_b=Harbor+Lights"), 400)

    def test_date_that_is_not_a_roster_change_is_400(self):
        self.assertEqual(self.code("/impact?team=Harbor+Lights&date=2020-01-01"), 400)

    def test_window_must_be_a_sensible_integer(self):
        base = "/impact?team=Harbor+Lights&date=2025-07-25&window="
        self.assertEqual(self.code(base + "abc"), 400)
        self.assertEqual(self.code(base + "100000"), 400)

    def test_sql_injection_attempt_is_just_an_unknown_team(self):
        self.assertEqual(self.code("/team?name=x'%3B+DROP+TABLE+teams%3B--"), 404)
        self.assertEqual(self.text("/team")[0], 200)                # tables still exist

    def test_errors_do_not_leak_stack_traces(self):
        _, html = self.text("/impact?team=Nope")
        self.assertNotIn("Traceback", html)

    def test_unknown_url_is_a_friendly_404(self):
        status, html = self.text("/does-not-exist")
        self.assertEqual(status, 404)
        self.assertIn("does not exist", html)

    def test_team_names_are_escaped_in_html(self):
        _, html = self.text("/impact?team=%3Cscript%3Ealert(1)%3C/script%3E")
        self.assertNotIn("<script>alert(1)", html)


class SecurityAndImportTests(AppTestCase):
    def test_post_without_csrf_token_is_rejected(self):
        self.assertEqual(self.client.post("/data/clear", data={"confirm": "yes"}).status_code, 400)

    def test_post_from_a_brand_new_session_is_sent_to_login_and_changes_nothing(self):
        fresh = self.app.test_client()
        for data in ({"confirm": "yes"}, {"confirm": "yes", "csrf_token": ""}):
            r = fresh.post("/data/clear", data=data)
            self.assertEqual((r.status_code, r.headers["Location"].split("?")[0]), (302, "/login"))
        self.assertGreater(int(re.search(r"(\d[\d,]*) maps", self.text("/data")[1]).group(1).replace(",", "")), 0)

    def test_login_post_without_a_token_is_rejected_even_from_a_fresh_session(self):
        """Regression for the empty-token bug: no token was ever issued, so nothing can match."""
        fresh = self.app.test_client()
        for data in ({"username": "admin", "password": "x"}, {"csrf_token": "", "username": "admin", "password": "x"}):
            self.assertEqual(fresh.post("/login", data=data).status_code, 400)

    def test_report_requires_post(self):
        self.assertEqual(self.client.get("/report").status_code, 405)

    def test_upload_of_non_csv_extension_is_rejected(self):
        r = self.post("/data/import", {"kind": "maps", "file": (io.BytesIO(b"x"), "evil.exe")},
                      content_type="multipart/form-data")
        self.assertEqual(r.status_code, 400)

    def test_oversized_upload_is_rejected_with_a_message(self):
        big = io.BytesIO(b"a" * (2 * 1024 * 1024 + 10))
        r = self.post("/data/import", {"kind": "maps", "file": (big, "big.csv")}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 413)
        self.assertIn("too large", r.get_data(as_text=True))

    def test_import_reports_row_errors_on_the_page(self):
        body = MAPS_HEADER + b"X1,2026-05-01,Mirage,Imp A,Imp B,13,4\nX2,not-a-date,Mirage,Imp A,Imp B,13,4\n"
        r = self.post("/data/import", {"kind": "maps", "file": (io.BytesIO(body), "m.csv")},
                      content_type="multipart/form-data")
        html = r.get_data(as_text=True)
        self.assertEqual(r.status_code, 200)
        self.assertIn("added 1", html)
        self.assertIn("line 3", html)

    def test_import_with_wrong_columns_shows_a_helpful_error(self):
        r = self.post("/data/import", {"kind": "maps", "file": (io.BytesIO(b"a,b\n1,2\n"), "m.csv")},
                      content_type="multipart/form-data")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Missing required column", r.get_data(as_text=True))

    def test_scraping_without_contact_email_explains_how_to_enable_it(self):
        _, html = self.text("/data")
        self.assertIn("CS2PM_SCRAPER_CONTACT", html)

    def test_report_is_generated_and_verified(self):
        r = self.post("/report", {"kind": "impact", "team": "Harbor Lights", "date": "2025-07-25", "window": "30"})
        html = r.get_data(as_text=True)
        self.assertEqual(r.status_code, 200)
        self.assertIn("Every number matched", html)

    def test_export_returns_csv_download(self):
        r = self.client.get("/export/maps.csv")
        self.assertEqual(r.mimetype, "text/csv")
        self.assertIn("attachment", r.headers["Content-Disposition"])
        self.assertEqual(self.client.get("/export/secrets.csv").status_code, 404)

    def test_security_headers_are_set(self):
        h = self.client.get("/").headers
        self.assertEqual(h["X-Content-Type-Options"], "nosniff")
        self.assertIn("default-src 'self'", h["Content-Security-Policy"])


if __name__ == "__main__":
    unittest.main()
