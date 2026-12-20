"""Phase 3 tests: login, logout, sessions, CSRF protection and role permissions."""
import re
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app import create_app  # noqa: E402
from app.db import connect  # noqa: E402
from app.utils.constants import ROLE_ADMIN, ROLE_STAFF  # noqa: E402
from app.utils.decorators import admin_required, roles_required  # noqa: E402
from app.utils.security import load_secret_key  # noqa: E402
from scripts.seed_database import seed_database  # noqa: E402


def token_from(html):
    """Read the CSRF token out of a page's hidden form field."""
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    return match.group(1) if match else None


class AuthTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmp.name) / "auth_test.db"
        seed_database(cls.db_path, reset=True)
        cls.app = create_app({"TESTING": True, "DATABASE": str(cls.db_path), "SECRET_KEY": "test-key"})

        # Small routes used only by the tests, to check the role decorators.
        cls.app.add_url_rule("/_test/admin", "t_admin", admin_required(lambda: "admin area"))
        cls.app.add_url_rule("/_test/both", "t_both", roles_required(ROLE_ADMIN, ROLE_STAFF)(lambda: "shared area"))
        cls.app.add_url_rule("/_test/post", "t_post", roles_required(ROLE_ADMIN, ROLE_STAFF)(lambda: "posted"),
                             methods=["POST"])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.client = self.app.test_client()

    def login(self, username, password, next_url=None, send_token=True):
        url = "/login" + (f"?next={next_url}" if next_url else "")
        page = self.client.get(url)
        data = {"username": username, "password": password}
        if send_token:
            data["csrf_token"] = token_from(page.get_data(as_text=True))
        return self.client.post(url, data=data)

    def page_token(self):
        """A valid token for the current session (taken from the login form)."""
        return token_from(self.client.get("/login").get_data(as_text=True))


class TestLogin(AuthTestCase):
    def test_login_page_loads_with_csrf_field(self):
        response = self.client.get("/login")
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(token_from(response.get_data(as_text=True)))

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    def test_admin_login_success(self):
        response = self.login("admin", "Admin@123")
        self.assertEqual(response.status_code, 302)
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("Gym Administrator", html)
        self.assertIn("admin", html)

    def test_staff_login_success(self):
        self.assertEqual(self.login("staff", "Staff@123").status_code, 302)
        self.assertIn("Reception Staff", self.client.get("/").get_data(as_text=True))

    def test_second_staff_account_works(self):
        self.assertEqual(self.login("sara.staff", "Staff@123").status_code, 302)

    def test_username_is_case_insensitive(self):
        self.assertEqual(self.login("ADMIN", "Admin@123").status_code, 302)

    def test_wrong_password_rejected_with_generic_message(self):
        response = self.login("admin", "wrong-password")
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Invalid username or password", html)
        self.assertEqual(self.client.get("/").status_code, 302)  # still logged out

    def test_unknown_user_gets_the_same_message(self):
        html = self.login("nobody", "whatever").get_data(as_text=True)
        self.assertIn("Invalid username or password", html)

    def test_empty_fields_rejected(self):
        html = self.login("", "").get_data(as_text=True)
        self.assertIn("Please enter both", html)

    def test_very_long_input_rejected(self):
        html = self.login("a" * 500, "b" * 500).get_data(as_text=True)
        self.assertIn("Invalid username or password", html)

    def test_username_kept_in_form_after_failure_but_password_not(self):
        html = self.login("admin", "secret-attempt").get_data(as_text=True)
        self.assertIn('value="admin"', html)
        self.assertNotIn("secret-attempt", html)

    def test_username_is_escaped_in_page(self):
        html = self.login('<script>alert(1)</script>', "x").get_data(as_text=True)
        self.assertNotIn("<script>alert(1)</script>", html)

    def test_disabled_account_cannot_log_in(self):
        with closing(connect(self.db_path)) as conn:
            conn.execute("UPDATE users SET is_active = 0 WHERE username = 'sara.staff'")
            conn.commit()
        try:
            html = self.login("sara.staff", "Staff@123").get_data(as_text=True)
            self.assertIn("disabled", html)
            self.assertEqual(self.client.get("/").status_code, 302)
        finally:
            with closing(connect(self.db_path)) as conn:
                conn.execute("UPDATE users SET is_active = 1 WHERE username = 'sara.staff'")
                conn.commit()

    def test_account_disabled_during_session_is_logged_out(self):
        self.login("sara.staff", "Staff@123")
        self.assertEqual(self.client.get("/").status_code, 200)
        with closing(connect(self.db_path)) as conn:
            conn.execute("UPDATE users SET is_active = 0 WHERE username = 'sara.staff'")
            conn.commit()
        try:
            self.assertEqual(self.client.get("/").status_code, 302)
        finally:
            with closing(connect(self.db_path)) as conn:
                conn.execute("UPDATE users SET is_active = 1 WHERE username = 'sara.staff'")
                conn.commit()

    def test_logged_in_user_visiting_login_goes_to_home(self):
        self.login("admin", "Admin@123")
        response = self.client.get("/login")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/"))


class TestRedirects(AuthTestCase):
    def test_next_page_is_used_after_login(self):
        response = self.login("admin", "Admin@123", next_url="/_test/admin")
        self.assertTrue(response.headers["Location"].endswith("/_test/admin"))

    def test_protected_page_sends_user_back_after_login(self):
        first = self.client.get("/_test/admin")
        self.assertIn("next=%2F_test%2Fadmin", first.headers["Location"])

    def test_external_next_is_ignored(self):
        for evil in ("https://evil.example.com", "//evil.example.com", "/\\evil.example.com", "javascript:alert(1)"):
            with self.subTest(evil=evil):
                client = self.app.test_client()
                page = client.get("/login")
                response = client.post("/login?next=" + evil, data={
                    "username": "admin", "password": "Admin@123", "csrf_token": token_from(page.get_data(as_text=True))})
                self.assertEqual(response.status_code, 302)
                self.assertNotIn("evil", response.headers["Location"])
                self.assertNotIn("javascript", response.headers["Location"])


class TestLogout(AuthTestCase):
    def test_logout_ends_the_session(self):
        self.login("admin", "Admin@123")
        token = token_from(self.client.get("/").get_data(as_text=True))
        response = self.client.post("/logout", data={"csrf_token": token})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_logout_by_link_is_not_allowed(self):
        self.login("admin", "Admin@123")
        self.assertEqual(self.client.get("/logout").status_code, 405)
        self.assertEqual(self.client.get("/").status_code, 200)  # still logged in

    def test_logout_requires_csrf_token(self):
        self.login("admin", "Admin@123")
        self.assertEqual(self.client.post("/logout").status_code, 400)
        self.assertEqual(self.client.get("/").status_code, 200)


class TestCsrf(AuthTestCase):
    def test_post_without_token_rejected(self):
        response = self.login("admin", "Admin@123", send_token=False)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get("/").status_code, 302)  # not logged in

    def test_post_with_wrong_token_rejected(self):
        self.client.get("/login")
        response = self.client.post("/login", data={"username": "admin", "password": "Admin@123", "csrf_token": "forged"})
        self.assertEqual(response.status_code, 400)

    def test_token_from_another_session_rejected(self):
        other = self.app.test_client()
        stolen = token_from(other.get("/login").get_data(as_text=True))
        self.client.get("/login")
        response = self.client.post("/login", data={"username": "admin", "password": "Admin@123", "csrf_token": stolen})
        self.assertEqual(response.status_code, 400)

    def test_token_in_header_is_accepted(self):
        self.login("admin", "Admin@123")
        token = token_from(self.client.get("/").get_data(as_text=True))
        response = self.client.post("/_test/post", headers={"X-CSRF-Token": token})
        self.assertEqual(response.status_code, 200)

    def test_csrf_token_changes_after_login(self):
        before = self.page_token()
        self.login("admin", "Admin@123")
        after = token_from(self.client.get("/").get_data(as_text=True))
        self.assertNotEqual(before, after)

    def test_non_ascii_token_does_not_crash(self):
        self.client.get("/login")
        response = self.client.post("/login", data={"username": "a", "password": "b", "csrf_token": "tök\u00e9n"})
        self.assertEqual(response.status_code, 400)


class TestRoles(AuthTestCase):
    def test_anonymous_is_redirected_from_admin_page(self):
        response = self.client.get("/_test/admin")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    def test_staff_gets_403_on_admin_page(self):
        self.login("staff", "Staff@123")
        response = self.client.get("/_test/admin")
        self.assertEqual(response.status_code, 403)
        self.assertIn("Access denied", response.get_data(as_text=True))

    def test_admin_can_open_admin_page(self):
        self.login("admin", "Admin@123")
        self.assertEqual(self.client.get("/_test/admin").status_code, 200)

    def test_both_roles_can_open_shared_page(self):
        for user, password in (("admin", "Admin@123"), ("staff", "Staff@123")):
            client = self.app.test_client()
            page = client.get("/login")
            client.post("/login", data={"username": user, "password": password,
                                        "csrf_token": token_from(page.get_data(as_text=True))})
            self.assertEqual(client.get("/_test/both").status_code, 200, user)


class TestSecurityBasics(AuthTestCase):
    def test_security_headers_present(self):
        response = self.client.get("/login")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_session_cookie_is_httponly(self):
        cookie = self.client.get("/login").headers.get("Set-Cookie", "")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)

    def test_custom_404_page(self):
        response = self.client.get("/does-not-exist")
        self.assertEqual(response.status_code, 404)
        self.assertIn("Page not found", response.get_data(as_text=True))

    def test_secret_key_is_created_once_and_reused(self):
        with tempfile.TemporaryDirectory() as folder:
            key_file = Path(folder) / "instance" / "secret.key"
            first = load_secret_key(key_file)
            self.assertGreaterEqual(len(first), 32)
            self.assertEqual(load_secret_key(key_file), first)

    def test_server_is_bound_to_localhost_only(self):
        from config import Config
        self.assertEqual(Config.HOST, "127.0.0.1")


if __name__ == "__main__":
    unittest.main()
