"""Phase 8: security review as automated tests (headers, CSP, cookies, sessions, secrets, errors)."""
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from tests.helpers import WebTestCase, log_in, token_from  # noqa: E402


class SecurityCase(WebTestCase):
    def pages(self):
        """Every page (GET route) the logged-in admin can open, with example ids."""
        urls = []
        for rule in self.app.url_map.iter_rules():
            if rule.endpoint == "static" or "GET" not in rule.methods or rule.endpoint in ("auth.login",):
                continue
            urls.append(re.sub(r"<int:\w+>", "1", rule.rule))
        return sorted(set(urls) | {"/payments/new?subscription_id=1", "/subscriptions/new?member_id=1", "/reports/revenue?preset=all"})


class TestHeaders(SecurityCase):
    def test_security_headers_on_every_kind_of_response(self):
        self.login()
        responses = [self.client.get(url) for url in self.pages()]
        responses += [self.client.get("/login"), self.client.get("/does-not-exist"), self.client.get("/members/99999999999999999999"),
                      self.client.post("/members/new", data={})]
        for response in responses:
            headers = response.headers
            self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(headers.get("X-Frame-Options"), "DENY")
            self.assertEqual(headers.get("Referrer-Policy"), "same-origin")
            self.assertIn("camera=()", headers.get("Permissions-Policy", ""))
            self.assertIn("default-src 'self'", headers.get("Content-Security-Policy", ""))
            if response.mimetype in ("text/html", "text/csv"):
                self.assertEqual(headers.get("Cache-Control"), "no-store")

    def test_content_security_policy_is_strict(self):
        csp = self.client.get("/login").headers["Content-Security-Policy"]
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("unsafe-eval", csp)
        script_rule = [part for part in csp.split(";") if part.strip().startswith("script-src")][0]
        self.assertNotIn("unsafe-inline", script_rule)
        for must in ("frame-ancestors 'none'", "object-src 'none'", "base-uri 'self'", "form-action 'self'"):
            self.assertIn(must, csp)
        self.assertNotRegex(csp, r"https?://")

    def test_cookie_flags(self):
        cookie = self.client.get("/login").headers.get("Set-Cookie", "")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)

    def test_session_lifetime_is_limited(self):
        from datetime import timedelta
        self.assertLessEqual(self.app.permanent_session_lifetime, timedelta(hours=12))

    def test_expired_session_cookie_is_refused(self):
        self.login()
        serializer = self.app.session_interface.get_signing_serializer(self.app)
        with self.client.session_transaction() as session:
            data = dict(session)
        with mock.patch("itsdangerous.timed.time.time", return_value=__import__("time").time() - 13 * 3600):
            old_cookie = serializer.dumps(data)
        client = self.app.test_client()
        client.set_cookie("session", old_cookie)
        self.assertEqual(client.get("/members/").status_code, 302)
        fresh = self.app.test_client()
        fresh.set_cookie("session", serializer.dumps(data))
        self.assertEqual(fresh.get("/members/").status_code, 200)                      # control: a current cookie works


class TestPagesAreSafe(SecurityCase):
    def test_no_inline_scripts_handlers_or_external_resources_on_any_page(self):
        self.login()
        for url in self.pages() + ["/login"]:
            html = self.client.get(url).get_data(as_text=True)
            self.assertNotRegex(html, r"\son[a-z]+\s*=", f"inline event handler on {url}")
            self.assertNotIn("javascript:", html.lower(), url)
            for script in re.findall(r"<script\b([^>]*)>", html):
                self.assertTrue("src=" in script or 'type="application/json"' in script, f"inline script on {url}: {script}")
            self.assertEqual(re.findall(r'(?:src|href|action)="(https?://[^"]+)"', html), [], url)
            self.assertNotIn("<iframe", html, url)

    def test_every_form_has_a_csrf_token_and_posts_to_this_site(self):
        self.login()
        for url in self.pages() + ["/login"]:
            html = self.client.get(url).get_data(as_text=True)
            for form in re.findall(r"<form\b([^>]*)>(.*?)</form>", html, re.S):
                attributes, body = form
                if 'method="post"' in attributes.lower():
                    self.assertIn('name="csrf_token"', body, f"POST form without token on {url}")
                    action = re.search(r'action="([^"]*)"', attributes)
                    self.assertTrue(not action or action.group(1).startswith("/"), f"form posts elsewhere on {url}")

    def test_passwords_are_stored_hashed_and_never_shown(self):
        for row in self.conn.execute("SELECT username, password_hash FROM users"):
            self.assertTrue(row["password_hash"].startswith("pbkdf2:sha256:"), row["username"])
            self.assertNotIn("Admin@123", row["password_hash"])
            self.assertNotIn("Staff@123", row["password_hash"])
        self.login()
        for url in self.pages():
            html = self.client.get(url).get_data(as_text=True)
            self.assertNotIn("pbkdf2:", html, url)
            self.assertNotIn("password_hash", html, url)
        with open(self.db_path, "rb") as handle:
            raw = handle.read()
        for secret in (b"Admin@123", b"Staff@123"):
            self.assertNotIn(secret, raw)

    def test_csrf_tokens_are_long_random_and_per_session(self):
        tokens = {token_from(self.app.test_client().get("/login").get_data(as_text=True)) for _ in range(5)}
        self.assertEqual(len(tokens), 5)
        self.assertTrue(all(len(t) >= 40 for t in tokens))

    def test_session_id_changes_at_login(self):
        client = self.app.test_client()
        before = client.get("/login")
        token = token_from(before.get_data(as_text=True))
        old = client.get_cookie("session").value
        client.post("/login", data={"username": "staff", "password": "Staff@123", "csrf_token": token})
        self.assertNotEqual(client.get_cookie("session").value, old)

    def test_errors_do_not_reveal_internals(self):
        """A crash shows a plain message, never a stack trace or the real error text."""
        app = create_app({"DATABASE": str(self.db_path), "SECRET_KEY": "k"})           # TESTING off, like the real server
        app.logger.disabled = True                                                        # the crash is expected here
        client = app.test_client()
        log_in(client, "admin", "Admin@123")
        with mock.patch("app.services.member_service.search_members", side_effect=RuntimeError("SECRET-INTERNAL-DETAIL /home/user/gym.py")):
            response = client.get("/members/")
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 500)
        self.assertIn("Something went wrong", html)
        for leak in ("SECRET-INTERNAL-DETAIL", "Traceback", "/home/user", "RuntimeError", "File \""):
            self.assertNotIn(leak, html)

    def test_database_error_page_hides_the_sql(self):
        import sqlite3
        app = create_app({"DATABASE": str(self.db_path), "SECRET_KEY": "k"})
        app.logger.disabled = True
        client = app.test_client()
        log_in(client, "admin", "Admin@123")
        with mock.patch("app.services.member_service.search_members", side_effect=sqlite3.OperationalError("no such table: secret_table")):
            html = client.get("/members/").get_data(as_text=True)
        self.assertNotIn("secret_table", html)
        self.assertIn("Database problem", html)

    def test_debug_mode_and_network_binding(self):
        from config import Config
        self.assertFalse(Config.DEBUG)
        self.assertEqual(Config.HOST, "127.0.0.1")
        self.assertFalse(self.app.debug)

    def test_secret_key_is_not_in_the_source_code(self):
        root = Path(__file__).resolve().parents[1]
        for path in list((root / "app").rglob("*.py")) + [root / "config.py", root / "run.py"]:
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"SECRET_KEY\"?\]?\s*=\s*[\"'][^\"']{4,}[\"']", str(path))


if __name__ == "__main__":
    unittest.main()
