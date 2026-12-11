"""Authentication, sessions, roles, and the account CLI."""
import os
import re
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone

import config
import manage
from app import create_app
from cs2pm import auth, db
from cs2pm.errors import AuthenticationError, LockedOutError, ValidationError
from tests.helpers import ADMIN_PW, VIEWER_PW, csrf_from, load_league, login, logged_in_client, make_user

T0 = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_db(self.conn)

    def test_password_is_stored_as_a_salted_hash_never_plain(self):
        auth.create_user(self.conn, "Alice", ADMIN_PW, "admin")
        stored = self.conn.execute("SELECT password_hash FROM users").fetchone()[0]
        self.assertNotIn(ADMIN_PW, stored)
        self.assertTrue(stored.startswith(("scrypt:", "pbkdf2:")))

    def test_same_password_gets_a_different_hash_each_time(self):
        auth.create_user(self.conn, "alice", ADMIN_PW, "admin")
        auth.create_user(self.conn, "bobby", ADMIN_PW, "viewer")
        hashes = {r[0] for r in self.conn.execute("SELECT password_hash FROM users")}
        self.assertEqual(len(hashes), 2)

    def test_usernames_are_case_insensitive_and_unique(self):
        auth.create_user(self.conn, "Alice", ADMIN_PW)
        with self.assertRaises(ValidationError):
            auth.create_user(self.conn, "ALICE", VIEWER_PW)

    def test_bad_usernames_roles_and_passwords_are_refused(self):
        for bad_name in ("ab", "has space", "a" * 33, "semi;colon", ""):
            with self.assertRaises(ValidationError):
                auth.create_user(self.conn, bad_name, ADMIN_PW)
        with self.assertRaises(ValidationError):
            auth.create_user(self.conn, "alice", ADMIN_PW, "superuser")
        for bad_pw in ("short", "a" * 129, "password123", "aaaaaaaaaaaa", "xx-alice-xx-yy"):
            with self.assertRaises(ValidationError, msg=bad_pw):
                auth.create_user(self.conn, "alice", bad_pw)

    def test_cannot_delete_the_last_admin(self):
        auth.create_user(self.conn, "alice", ADMIN_PW, "admin")
        with self.assertRaises(ValidationError):
            auth.delete_user(self.conn, "alice")
        auth.create_user(self.conn, "carol", VIEWER_PW, "admin")
        auth.delete_user(self.conn, "alice")
        self.assertEqual([u["username"] for u in auth.list_users(self.conn)], ["carol"])


class LoginTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_db(self.conn)
        auth.create_user(self.conn, "alice", ADMIN_PW, "admin")

    def attempt(self, user="alice", pw=ADMIN_PW, ip="1.2.3.4", now=T0):
        return auth.authenticate(self.conn, user, pw, ip, now=now)

    def test_correct_credentials_return_the_user(self):
        self.assertEqual(self.attempt(user="ALICE"), {"user_id": 1, "username": "alice", "role": "admin"})

    def test_unknown_user_and_wrong_password_look_identical(self):
        with self.assertRaises(AuthenticationError) as a:
            self.attempt(pw="wrong-password-here")
        with self.assertRaises(AuthenticationError) as b:
            self.attempt(user="nobody")
        self.assertEqual(a.exception.message, b.exception.message)
        self.assertEqual(a.exception.status, b.exception.status)

    def test_lockout_after_five_failures_even_for_the_right_password(self):
        for _ in range(auth.MAX_FAILURES):
            with self.assertRaises(AuthenticationError):
                self.attempt(pw="wrong-password-here")
        with self.assertRaises(LockedOutError) as ctx:
            self.attempt()
        self.assertIn("15 minutes", ctx.exception.message)

    def test_lockout_ends_after_the_window(self):
        for _ in range(auth.MAX_FAILURES):
            with self.assertRaises(AuthenticationError):
                self.attempt(pw="wrong-password-here")
        later = T0 + timedelta(minutes=auth.LOCKOUT_MINUTES + 1)
        self.assertEqual(self.attempt(now=later)["username"], "alice")

    def test_lockout_is_per_username_and_ip(self):
        for _ in range(auth.MAX_FAILURES):
            with self.assertRaises(AuthenticationError):
                self.attempt(pw="wrong-password-here", ip="9.9.9.9")
        self.assertEqual(self.attempt(ip="1.2.3.4")["username"], "alice")

    def test_success_clears_earlier_failures(self):
        for _ in range(auth.MAX_FAILURES - 1):
            with self.assertRaises(AuthenticationError):
                self.attempt(pw="wrong-password-here")
        self.attempt()
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM login_failures").fetchone()[0], 0)

    def test_failures_about_unknown_users_are_also_counted(self):
        for _ in range(auth.MAX_FAILURES):
            with self.assertRaises(AuthenticationError):
                self.attempt(user="ghost")
        with self.assertRaises(LockedOutError):
            self.attempt(user="ghost")


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_db(self.conn)
        self.uid = auth.create_user(self.conn, "alice", ADMIN_PW, "admin")

    def test_only_a_hash_of_the_token_is_stored(self):
        token = auth.create_session(self.conn, self.uid, "ip", now=T0)
        stored = self.conn.execute("SELECT token_hash FROM sessions").fetchone()[0]
        self.assertNotEqual(stored, token)
        self.assertEqual(auth.lookup_session(self.conn, token, now=T0)["username"], "alice")

    def test_unknown_token_is_rejected(self):
        self.assertIsNone(auth.lookup_session(self.conn, "not-a-real-token", now=T0))

    def test_idle_timeout_expires_the_session(self):
        token = auth.create_session(self.conn, self.uid, "", now=T0)
        self.assertIsNone(auth.lookup_session(self.conn, token, now=T0 + timedelta(minutes=auth.IDLE_MINUTES + 1)))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 0)

    def test_activity_extends_idle_time_but_not_the_absolute_limit(self):
        token = auth.create_session(self.conn, self.uid, "", now=T0)
        t = T0
        for _ in range(12):                                   # active every 90 minutes: never idle
            t += timedelta(minutes=90)
            if t - T0 > timedelta(hours=auth.ABSOLUTE_HOURS):
                self.assertIsNone(auth.lookup_session(self.conn, token, now=t))
                return
            self.assertIsNotNone(auth.lookup_session(self.conn, token, now=t))
        self.fail("the absolute limit was never reached")

    def test_logout_deletes_the_server_side_session(self):
        token = auth.create_session(self.conn, self.uid, "", now=T0)
        auth.end_session(self.conn, token)
        self.assertIsNone(auth.lookup_session(self.conn, token, now=T0))

    def test_changing_a_password_ends_every_session(self):
        token = auth.create_session(self.conn, self.uid, "", now=T0)
        auth.set_password(self.conn, "alice", "a-brand-new-password")
        self.assertIsNone(auth.lookup_session(self.conn, token, now=T0))
        self.assertEqual(auth.authenticate(self.conn, "alice", "a-brand-new-password", "", now=T0)["username"], "alice")

    def test_deleting_a_user_ends_their_sessions(self):
        auth.create_user(self.conn, "carol", VIEWER_PW, "admin")
        token = auth.create_session(self.conn, self.uid, "", now=T0)
        auth.delete_user(self.conn, "alice")
        self.assertIsNone(auth.lookup_session(self.conn, token, now=T0))


class HelperTests(unittest.TestCase):
    def test_safe_next_only_allows_local_paths(self):
        self.assertEqual(auth.safe_next("/impact?team=A"), "/impact?team=A")
        for evil in ("https://evil.example", "//evil.example", "/\\evil.example", "javascript:alert(1)", "evil", "", None,
                     "///evil.example", "/ok\\@evil"):
            self.assertEqual(auth.safe_next(evil), "/", evil)

    def test_secret_key_is_created_once_with_private_permissions(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "instance", "secret_key")
            first = auth.load_or_create_secret(path)
            self.assertEqual(first, auth.load_or_create_secret(path))
            self.assertGreaterEqual(len(first), 64)
            if os.name == "posix":
                self.assertEqual(os.stat(path).st_mode & 0o077, 0)

    def test_dotenv_loader_sets_missing_values_and_never_overrides_real_ones(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, ".env")
            open(path, "w").write('# c\nA_TEST_ONE="quoted"\nA_TEST_TWO=plain\nA_TEST_THREE=\nbad line\n')
            os.environ["A_TEST_TWO"] = "already-set"
            try:
                loaded = config.load_dotenv(path)
                self.assertEqual(loaded, ["A_TEST_ONE"])
                self.assertEqual(os.environ["A_TEST_ONE"], "quoted")
                self.assertEqual(os.environ["A_TEST_TWO"], "already-set")
                self.assertNotIn("A_TEST_THREE", os.environ)
            finally:
                for k in ("A_TEST_ONE", "A_TEST_TWO"):
                    os.environ.pop(k, None)

    def test_missing_dotenv_file_is_fine(self):
        self.assertEqual(config.load_dotenv("/nonexistent/.env"), [])


class WebLoginTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.app = create_app({"DB_PATH": os.path.join(self.dir.name, "t.db"), "TESTING": True, "SECRET_KEY": "k"})
        make_user(self.app, "admin", ADMIN_PW, "admin")
        make_user(self.app, "viewer", VIEWER_PW, "viewer")
        self.anon = self.app.test_client()

    def tearDown(self):
        self.dir.cleanup()

    def test_every_page_redirects_anonymous_visitors_to_login(self):
        for url in ("/", "/team", "/impact", "/scout", "/data", "/export/maps.csv", "/export/roster.csv", "/nope"):
            r = self.anon.get(url)
            self.assertEqual((r.status_code, r.headers["Location"].split("?")[0]), (302, "/login"), url)
        for url in ("/report", "/data/import", "/data/scrape", "/data/cito", "/data/clear", "/logout"):
            r = self.anon.post(url, data={})
            self.assertEqual((r.status_code, r.headers["Location"].split("?")[0]), (302, "/login"), url)

    def test_login_page_and_static_files_are_public(self):
        self.assertEqual(self.anon.get("/login").status_code, 200)
        self.assertEqual(self.anon.get("/static/style.css").status_code, 200)

    def test_successful_login_sets_a_session_and_redirects_back(self):
        r = login(self.anon, next="/team")
        self.assertEqual((r.status_code, r.headers["Location"]), (302, "/team"))
        self.assertEqual(self.anon.get("/team").status_code, 200)

    def test_open_redirect_attempts_go_to_the_home_page(self):
        for evil in ("https://evil.example/x", "//evil.example"):
            self.assertEqual(login(self.app.test_client(), next=evil).headers["Location"], "/")

    def test_wrong_password_and_unknown_user_give_the_same_answer(self):
        a = login(self.anon, "admin", "wrong-password-here")
        b = login(self.anon, "ghost", "wrong-password-here")
        self.assertEqual((a.status_code, b.status_code), (401, 401))
        self.assertIn("Incorrect username or password.", a.get_data(as_text=True))
        self.assertIn("Incorrect username or password.", b.get_data(as_text=True))
        self.assertEqual(self.anon.get("/team").status_code, 302)

    def test_lockout_returns_429_with_a_message(self):
        for _ in range(auth.MAX_FAILURES):
            login(self.anon, "admin", "wrong-password-here")
        r = login(self.anon, "admin", ADMIN_PW)
        self.assertEqual(r.status_code, 429)
        self.assertIn("Too many failed attempts", r.get_data(as_text=True))

    def test_password_is_never_echoed_back(self):
        r = login(self.anon, "admin", "wrong-password-here")
        self.assertNotIn("wrong-password-here", r.get_data(as_text=True))

    def test_csrf_token_changes_at_login_so_a_planted_token_is_useless(self):
        before = csrf_from(self.anon.get("/login").get_data(as_text=True))
        login(self.anon)
        after = csrf_from(self.anon.get("/data").get_data(as_text=True))
        self.assertNotEqual(before, after)

    def test_logout_ends_the_session_even_if_the_cookie_is_replayed(self):
        client = logged_in_client(self.app, "second", "yet-another-long-secret", "admin")
        cookie = client.get_cookie("session")
        token = csrf_from(client.get("/data").get_data(as_text=True))
        self.assertEqual(client.post("/logout", data={"csrf_token": token}).status_code, 302)
        replay = self.app.test_client()
        replay.set_cookie("session", cookie.value)
        self.assertEqual(replay.get("/team").status_code, 302)

    def test_logout_requires_the_csrf_token(self):
        client = logged_in_client(self.app, "third", "long-enough-secret-words", "admin")
        self.assertEqual(client.post("/logout", data={}).status_code, 400)
        self.assertEqual(client.get("/team").status_code, 200)

    def test_a_deleted_user_loses_access_immediately(self):
        client = logged_in_client(self.app, "temp", "short-lived-account-pass", "viewer")
        self.assertEqual(client.get("/team").status_code, 200)
        with closing(db.connect(self.app.config["DB_PATH"])) as conn:
            auth.delete_user(conn, "temp")
        self.assertEqual(client.get("/team").status_code, 302)

    def test_login_page_explains_how_to_create_the_first_account_when_none_exist(self):
        with tempfile.TemporaryDirectory() as d:
            app = create_app({"DB_PATH": os.path.join(d, "empty.db"), "TESTING": True, "SECRET_KEY": "k"})
            html = app.test_client().get("/login").get_data(as_text=True)
        self.assertIn("python manage.py create-user", html)
        self.assertNotIn("python manage.py create-user", self.anon.get("/login").get_data(as_text=True))

    def test_session_cookie_flags(self):
        login(self.anon)
        cookie = self.anon.get_cookie("session")
        self.assertTrue(cookie.http_only)
        self.assertEqual(cookie.same_site, "Lax")


class RoleTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.app = create_app({"DB_PATH": os.path.join(self.dir.name, "t.db"), "TESTING": True, "SECRET_KEY": "k"})
        self.admin = logged_in_client(self.app, "admin", ADMIN_PW, "admin")
        load_league(self.app)
        self.viewer = logged_in_client(self.app, "viewer", VIEWER_PW, "viewer")
        self.vtoken = csrf_from(self.viewer.get("/data").get_data(as_text=True))

    def tearDown(self):
        self.dir.cleanup()

    def test_viewer_can_read_everything(self):
        for url in ("/", "/team", "/team?name=Harbor+Lights", "/impact?team=Harbor+Lights&date=2025-07-25",
                    "/scout?team_a=Harbor+Lights&team_b=Tidewater", "/data", "/export/maps.csv"):
            self.assertEqual(self.viewer.get(url).status_code, 200, url)

    def test_viewer_cannot_change_data_or_spend_credits(self):
        for url in ("/data/import", "/data/scrape", "/data/cito", "/data/clear"):
            r = self.viewer.post(url, data={"csrf_token": self.vtoken, "confirm": "yes", "teams": "mouz"})
            self.assertEqual(r.status_code, 403, url)
        with closing(db.connect(self.app.config["DB_PATH"])) as conn:
            self.assertGreater(db.counts(conn)["maps"], 0)          # nothing was deleted

    def test_viewer_does_not_see_admin_forms(self):
        html = self.viewer.get("/data").get_data(as_text=True)
        self.assertIn("view-only access", html)
        for hidden in ("Delete all data", "Sync from Cito", "Fetch roster changes", "Import a CSV"):
            self.assertNotIn(hidden, html)

    def test_admin_sees_admin_forms(self):
        html = self.admin.get("/data").get_data(as_text=True)
        self.assertIn("Delete all data", html)
        self.assertNotIn("view-only access", html)

    def test_viewer_can_write_a_report_but_not_use_the_ai_writer(self):
        called = []
        from cs2pm import report
        original = report.default_llm
        report.default_llm = lambda: (lambda facts, fb: called.append(1) or "x")
        try:
            r = self.viewer.post("/report", data={"csrf_token": self.vtoken, "kind": "scout", "team_a": "Harbor Lights",
                                                  "team_b": "Tidewater", "scope": "latest", "use_ai": "yes"})
        finally:
            report.default_llm = original
        self.assertEqual(r.status_code, 200)
        self.assertEqual(called, [])
        self.assertIn("Template writer", r.get_data(as_text=True))

    def test_nav_shows_who_is_logged_in(self):
        html = self.viewer.get("/team").get_data(as_text=True)
        self.assertIn('<div class="name">viewer</div>', html)
        self.assertIn('<div class="role">Viewer</div>', html)


class CliTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "cli.db")

    def tearDown(self):
        self.dir.cleanup()

    def run_cli(self, *argv, password=ADMIN_PW):
        return manage.run(list(argv), ask=lambda: password, path=self.path)

    def test_create_list_set_password_delete(self):
        self.assertEqual(self.run_cli("create-user", "Alice", "--role", "admin"), 0)
        self.assertEqual(self.run_cli("create-user", "bobby"), 0)
        self.assertEqual(self.run_cli("set-password", "bobby", password="a-new-long-password"), 0)
        self.assertEqual(self.run_cli("delete-user", "bobby"), 0)
        self.assertEqual(self.run_cli("list-users"), 0)
        with closing(db.connect(self.path)) as conn:
            self.assertEqual([u["username"] for u in auth.list_users(conn)], ["alice"])

    def test_errors_return_a_nonzero_exit_code_with_a_message(self):
        self.assertEqual(self.run_cli("create-user", "alice", password="short"), 1)
        self.assertEqual(self.run_cli("create-user", "x!"), 1)
        self.assertEqual(self.run_cli("delete-user", "ghost"), 1)


if __name__ == "__main__":
    unittest.main()
