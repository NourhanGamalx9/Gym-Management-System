"""Phase 8: user management (admin only), password changes, sessions and login throttling."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.utils.throttle import AttemptLimiter  # noqa: E402
from app.utils.validators import check_new_password, check_username, parse_id, to_ascii_digits  # noqa: E402
from tests.helpers import WebTestCase, log_in, template_db, token_from  # noqa: E402

NEW = {"username": "new.user", "full_name": "New Person", "role": "staff", "password": "Secret123", "password_confirm": "Secret123", "is_active": "1"}


class UserTestCase(WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def user_row(self, username):
        return self.conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()

    def other_client(self, username, password):
        client = self.app.test_client()
        log_in(client, username, password)
        return client


class TestValidators(unittest.TestCase):
    def test_usernames(self):
        for good in ("abc", "new.user", "a-b_c", "Sara99", "a" * 30, "9lives"):
            self.assertIsNone(check_username(good)[1], good)
        for bad in ("", "ab", "a" * 31, "has space", "-lead", ".lead", "_x_", "ünï", "a@b", "a/b", "<b>", "x;y", "علي"):
            self.assertIsNotNone(check_username(bad)[1], bad)

    def test_passwords(self):
        for good in ("Secret123", "abcdefg1", "ملك12345a", "x" * 120 + "1a"[:2]):
            self.assertIsNone(check_new_password(good)[1], good)
        for bad in ("", "short1", "onlyletters", "12345678", "password", "Password1".lower(), "a" * 129 + "1", "        ", "abc 123"[:5]):
            self.assertIsNotNone(check_new_password(bad)[1], bad)
        self.assertIsNotNone(check_new_password("Nour1234", "nour1234")[1])        # same as the username

    def test_ids_and_digits(self):
        self.assertEqual(parse_id("12"), 12)
        for bad in ("", " ", "-1", "1.5", "abc", "²", "٣", "9" * 19, "1 2", None, 5):
            self.assertIsNone(parse_id(bad), repr(bad))
        self.assertEqual(to_ascii_digits("٠١٢٣٤٥٦٧٨٩۰۱۲۳"), "01234567890123")


class TestUserList(UserTestCase):
    def test_admin_sees_all_accounts_and_the_menu_entry(self):
        html = self.html("/users/")
        for name in ("admin", "staff", "sara.staff"):
            self.assertIn(name, html)
        self.assertIn("<span>Users</span>", self.html("/"))
        self.assertIn("You", html)
        recorded = self.scalar("SELECT COUNT(*) FROM payments WHERE received_by = 1")
        self.assertIn(f"{recorded} payments", html)

    def test_staff_has_no_menu_entry_and_no_access(self):
        self.client = self.app.test_client()
        self.login("staff")
        self.assertNotIn("<span>Users</span>", self.html("/"))
        for url in ("/users/", "/users/new", "/users/1/edit", "/users/1/password"):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.post("/users/new", NEW).status_code, 403)
        self.assertEqual(self.post("/users/1/toggle").status_code, 403)
        self.assertIsNone(self.user_row("new.user"))

    def test_anonymous_is_redirected(self):
        anonymous = self.app.test_client()
        for url in ("/users/", "/users/new", "/users/1/edit"):
            self.assertEqual(anonymous.get(url).status_code, 302, url)


class TestCreateUser(UserTestCase):
    def test_new_staff_account_can_log_in(self):
        response = self.post("/users/new", NEW)
        self.assertEqual(response.status_code, 302)
        row = self.user_row("new.user")
        self.assertEqual((row["full_name"], row["role"], row["is_active"]), ("New Person", "staff", 1))
        self.assertNotIn("Secret123", row["password_hash"])
        self.assertTrue(row["password_hash"].startswith("pbkdf2:"))
        client = self.other_client("new.user", "Secret123")
        self.assertEqual(client.get("/").status_code, 200)
        self.assertEqual(client.get("/users/").status_code, 403)              # staff powers only

    def test_new_admin_account_has_admin_powers(self):
        self.post("/users/new", {**NEW, "role": "admin"})
        self.assertEqual(self.other_client("new.user", "Secret123").get("/users/").status_code, 200)

    def test_account_can_be_created_disabled(self):
        self.post("/users/new", {k: v for k, v in NEW.items() if k != "is_active"})
        self.assertEqual(self.user_row("new.user")["is_active"], 0)
        client = self.other_client("new.user", "Secret123")
        self.assertEqual(client.get("/").status_code, 302)

    def test_invalid_input(self):
        cases = [("username", "", "Username must be"), ("username", "ab", "Username must be"), ("username", "has space", "Username must be"),
                 ("username", "admin", "already taken"), ("username", "ADMIN", "already taken"), ("username", "Staff", "already taken"),
                 ("full_name", "", "Full name is required"), ("full_name", "N4me", "only letters"),
                 ("role", "superuser", "valid role"), ("role", "", "valid role"),
                 ("password", "short1", "at least 8"), ("password", "alllettersnodigit", "letter and one digit"),
                 ("password", "password1", "too easy"), ("password_confirm", "Different123", "not the same")]
        before = self.scalar("SELECT COUNT(*) FROM users")
        for field, value, message in cases:
            with self.subTest(field=field, value=value):
                response = self.post("/users/new", {**NEW, field: value})
                html = response.get_data(as_text=True)
                self.assertEqual(response.status_code, 200)
                self.assertIn(message, html)
                self.assertEqual(self.scalar("SELECT COUNT(*) FROM users"), before)

    def test_passwords_are_never_sent_back_to_the_browser(self):
        html = self.post("/users/new", {**NEW, "username": "x"}).get_data(as_text=True)      # fails validation
        self.assertNotIn("Secret123", html)
        self.assertIn('value="New Person"', html)                                           # other values are kept

    def test_csrf_is_required(self):
        self.assertEqual(self.post("/users/new", NEW, token=False).status_code, 400)
        self.assertIsNone(self.user_row("new.user"))

    def test_names_are_escaped(self):
        self.post("/users/new", NEW)
        self.conn.execute("UPDATE users SET full_name = '<script>alert(1)</script>' WHERE username = 'new.user'")
        self.conn.commit()
        html = self.html("/users/")
        self.assertNotIn("<script>alert(1)", html)
        self.assertIn("&lt;script&gt;", html)


class TestEditToggleAndSafetyRules(UserTestCase):
    def test_edit_name_and_role(self):
        staff_id = self.user_row("staff")["id"]
        self.assertEqual(self.post(f"/users/{staff_id}/edit", {"full_name": "Renamed Person", "role": "admin", "is_active": "1"}).status_code, 302)
        row = self.user_row("staff")
        self.assertEqual((row["full_name"], row["role"], row["username"]), ("Renamed Person", "admin", "staff"))

    def test_username_cannot_be_changed(self):
        staff_id = self.user_row("staff")["id"]
        self.post(f"/users/{staff_id}/edit", {"username": "hacker", "full_name": "Reception Staff", "role": "staff", "is_active": "1"})
        self.assertIsNotNone(self.user_row("staff"))
        self.assertIsNone(self.user_row("hacker"))

    def test_edit_validation(self):
        staff_id = self.user_row("staff")["id"]
        html = self.post(f"/users/{staff_id}/edit", {"full_name": "", "role": "root", "is_active": "1"}).get_data(as_text=True)
        self.assertIn("Full name is required", html)
        self.assertIn("valid role", html)

    def test_disable_and_enable(self):
        staff_id = self.user_row("staff")["id"]
        self.post(f"/users/{staff_id}/toggle")
        self.assertEqual(self.user_row("staff")["is_active"], 0)
        html = self.html("/users/")
        self.assertIn("Disabled", html)
        self.assertEqual(self.other_client("staff", "Staff@123").get("/").status_code, 302)    # cannot log in
        self.post(f"/users/{staff_id}/toggle")
        self.assertEqual(self.user_row("staff")["is_active"], 1)
        self.assertEqual(self.other_client("staff", "Staff@123").get("/").status_code, 200)

    def test_disabling_signs_the_person_out_immediately(self):
        client = self.other_client("staff", "Staff@123")
        self.assertEqual(client.get("/members/").status_code, 200)
        self.post(f"/users/{self.user_row('staff')['id']}/toggle")
        self.assertEqual(client.get("/members/").status_code, 302)

    def test_role_change_takes_effect_at_once(self):
        client = self.other_client("staff", "Staff@123")
        self.assertEqual(client.get("/trainers/new").status_code, 403)
        staff_id = self.user_row("staff")["id"]
        self.post(f"/users/{staff_id}/edit", {"full_name": "Reception Staff", "role": "admin", "is_active": "1"})
        self.assertEqual(client.get("/trainers/new").status_code, 200)

    def test_you_cannot_disable_yourself(self):
        me = self.user_row("admin")["id"]
        self.assertNotIn(f"/users/{me}/toggle", self.html("/users/"))                 # no button
        response = self.post(f"/users/{me}/toggle", follow_redirects=True)
        self.assertIn("cannot disable your own account", response.get_data(as_text=True))
        self.assertEqual(self.user_row("admin")["is_active"], 1)

    def test_you_cannot_change_your_own_role_or_status_through_the_form(self):
        me = self.user_row("admin")["id"]
        self.post(f"/users/{me}/edit", {"full_name": "Admin Renamed", "role": "staff"})       # tries to demote and disable itself
        row = self.user_row("admin")
        self.assertEqual((row["full_name"], row["role"], row["is_active"]), ("Admin Renamed", "admin", 1))

    def test_the_last_active_administrator_is_protected(self):
        self.post("/users/new", {**NEW, "role": "admin"})
        other = self.user_row("new.user")["id"]
        me = self.user_row("admin")["id"]
        # Two admins exist. The second admin (a second client) tries to remove the first one.
        second = self.other_client("new.user", "Secret123")
        token = token_from(second.get("/").get_data(as_text=True))
        self.assertEqual(second.post(f"/users/{me}/toggle", data={"csrf_token": token}).status_code, 302)      # allowed: 2 admins
        self.assertEqual(self.user_row("admin")["is_active"], 0)
        # Now only new.user is an active admin: demoting/disabling it must be refused (also by itself).
        response = second.post(f"/users/{other}/edit", data={"csrf_token": token, "full_name": "New Person", "role": "staff"})
        self.assertEqual(self.user_row("new.user")["role"], "admin")
        self.assertEqual(second.post(f"/users/{other}/toggle", data={"csrf_token": token}).status_code, 302)
        self.assertEqual(self.user_row("new.user")["is_active"], 1)
        self.assertGreater(self.scalar("SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1"), 0)
        self.assertIn(response.status_code, (200, 302))

    def test_service_refuses_to_leave_the_system_without_an_admin(self):
        """Direct check of the rule: with one active admin, nothing may remove its admin power."""
        from app.services import user_service
        from app.services.errors import ServiceError
        self.conn.execute("UPDATE users SET is_active = 0 WHERE role = 'admin' AND username != 'admin'")
        self.conn.commit()
        self.post("/users/new", {**NEW, "role": "staff"})
        actor = self.user_row("new.user")["id"]
        admin_id = self.user_row("admin")["id"]
        with self.app.test_request_context():
            with self.assertRaises(ServiceError):
                user_service.set_active(admin_id, False, actor)
            with self.assertRaises(ServiceError):
                user_service.update_user(admin_id, {"full_name": "A", "role": "staff", "is_active": 1}, actor)
        self.assertEqual(self.user_row("admin")["is_active"], 1)

    def test_missing_users_and_methods(self):
        self.assertEqual(self.client.get("/users/9999/edit").status_code, 404)
        self.assertEqual(self.client.get("/users/9999/password").status_code, 404)
        self.assertEqual(self.post("/users/9999/toggle").status_code, 404)
        self.assertEqual(self.client.get("/users/1/toggle").status_code, 405)
        self.assertEqual(self.post("/users/1/toggle", token=False).status_code, 400)

    def test_toggle_asks_for_confirmation(self):
        self.assertRegex(self.html("/users/"), r'data-confirm="Disable the account')


class TestPasswords(UserTestCase):
    def test_admin_can_reset_a_password_and_the_old_one_stops_working(self):
        staff_id = self.user_row("staff")["id"]
        old_hash = self.user_row("staff")["password_hash"]
        response = self.post(f"/users/{staff_id}/password", {"password": "Fresh4567", "password_confirm": "Fresh4567"})
        self.assertEqual(response.status_code, 302)
        self.assertNotEqual(self.user_row("staff")["password_hash"], old_hash)
        self.assertEqual(self.other_client("staff", "Staff@123").get("/").status_code, 302)
        self.assertEqual(self.other_client("staff", "Fresh4567").get("/").status_code, 200)

    def test_reset_signs_out_the_users_existing_sessions(self):
        client = self.other_client("staff", "Staff@123")
        self.assertEqual(client.get("/members/").status_code, 200)
        self.post(f"/users/{self.user_row('staff')['id']}/password", {"password": "Fresh4567", "password_confirm": "Fresh4567"})
        self.assertEqual(client.get("/members/").status_code, 302)

    def test_reset_validation(self):
        staff_id = self.user_row("staff")["id"]
        before = self.user_row("staff")["password_hash"]
        for data, message in (({"password": "short1", "password_confirm": "short1"}, "at least 8"),
                              ({"password": "Fresh4567", "password_confirm": "Other4567"}, "not the same"),
                              ({"password": "staff", "password_confirm": "staff"}, "at least 8"),
                              ({"password": "", "password_confirm": ""}, "at least 8")):
            html = self.post(f"/users/{staff_id}/password", data).get_data(as_text=True)
            self.assertIn(message, html)
        self.assertEqual(self.user_row("staff")["password_hash"], before)

    def test_admin_is_pointed_to_the_own_password_page_for_self(self):
        me = self.user_row("admin")["id"]
        response = self.client.get(f"/users/{me}/password")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/account/password", response.headers["Location"])

    def test_everyone_can_change_their_own_password(self):
        client = self.other_client("staff", "Staff@123")
        token = token_from(client.get("/account/password").get_data(as_text=True))
        response = client.post("/account/password", data={"csrf_token": token, "current_password": "Staff@123",
                                                           "password": "Better9876", "password_confirm": "Better9876"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(client.get("/members/").status_code, 200)                    # this session continues
        self.assertEqual(self.other_client("staff", "Staff@123").get("/").status_code, 302)
        self.assertEqual(self.other_client("staff", "Better9876").get("/").status_code, 200)

    def test_changing_your_password_signs_out_your_other_sessions(self):
        first = self.other_client("staff", "Staff@123")
        second = self.other_client("staff", "Staff@123")
        token = token_from(second.get("/account/password").get_data(as_text=True))
        second.post("/account/password", data={"csrf_token": token, "current_password": "Staff@123", "password": "Better9876", "password_confirm": "Better9876"})
        self.assertEqual(first.get("/members/").status_code, 302)
        self.assertEqual(second.get("/members/").status_code, 200)

    def test_change_password_validation(self):
        client = self.other_client("staff", "Staff@123")
        token = token_from(client.get("/account/password").get_data(as_text=True))
        cases = [({"current_password": "wrong", "password": "Better9876", "password_confirm": "Better9876"}, "current password is not correct"),
                 ({"current_password": "Staff@123", "password": "Better9876", "password_confirm": "Nope9876"}, "not the same"),
                 ({"current_password": "Staff@123", "password": "tiny1", "password_confirm": "tiny1"}, "at least 8"),
                 ({"current_password": "Staff@123", "password": "Staff@123", "password_confirm": "Staff@123"}, "different from the current")]
        before = self.user_row("staff")["password_hash"]
        for data, message in cases:
            html = client.post("/account/password", data={"csrf_token": token, **data}).get_data(as_text=True)
            self.assertIn(message, html)
            self.assertNotIn("Better9876", html)
        self.assertEqual(self.user_row("staff")["password_hash"], before)

    def test_change_password_needs_login_and_csrf(self):
        self.assertEqual(self.app.test_client().get("/account/password").status_code, 302)
        self.assertEqual(self.post("/account/password", {"current_password": "Admin@123", "password": "Better9876", "password_confirm": "Better9876"}, token=False).status_code, 400)
        self.assertIn("Change password", self.html("/"))                              # link in the user menu

    def test_old_style_session_cookies_are_rejected(self):
        """The session must carry the password token; a bare user id is no longer enough."""
        with self.client.session_transaction() as session:
            session["_user_id"] = "1"
        self.assertEqual(self.client.get("/members/").status_code, 302)
        with self.client.session_transaction() as session:
            session["_user_id"] = "1.forged"
        self.assertEqual(self.client.get("/members/").status_code, 302)
        with self.client.session_transaction() as session:
            session["_user_id"] = "99999999999999999999.x"
        self.assertEqual(self.client.get("/members/").status_code, 302)


class TestLoginThrottle(WebTestCase):
    def test_limiter_logic_with_a_fake_clock(self):
        now = [1000.0]
        limiter = AttemptLimiter(max_attempts=3, window_seconds=60, clock=lambda: now[0])
        for _ in range(2):
            limiter.register_failure("k")
        self.assertEqual(limiter.seconds_to_wait("k"), 0)
        limiter.register_failure("k")
        self.assertGreater(limiter.seconds_to_wait("k"), 0)
        self.assertLessEqual(limiter.seconds_to_wait("k"), 61)
        self.assertEqual(limiter.seconds_to_wait("other"), 0)                       # other users are not affected
        now[0] += 61
        self.assertEqual(limiter.seconds_to_wait("k"), 0)                           # the block ends by itself
        limiter.register_failure("k"); limiter.register_failure("k"); limiter.register_failure("k")
        limiter.reset("k")
        self.assertEqual(limiter.seconds_to_wait("k"), 0)

    def test_limiter_does_not_grow_forever(self):
        limiter = AttemptLimiter()
        for number in range(7000):
            limiter.register_failure(f"user{number}")
        self.assertLessEqual(len(limiter._failures), 6000)

    def attempt(self, client, username, password):
        page = client.get("/login")
        return client.post("/login", data={"username": username, "password": password, "csrf_token": token_from(page.get_data(as_text=True))})

    def test_too_many_wrong_passwords_block_further_attempts(self):
        client = self.app.test_client()
        for _ in range(5):
            self.assertEqual(self.attempt(client, "admin", "wrong").status_code, 200)
        blocked = self.attempt(client, "admin", "Admin@123")                         # even the right password is refused now
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("Too many failed attempts", blocked.get_data(as_text=True))
        self.assertEqual(client.get("/").status_code, 302)

    def test_other_usernames_and_a_success_are_not_blocked_by_someone_elses_failures(self):
        client = self.app.test_client()
        for _ in range(5):
            self.attempt(client, "admin", "wrong")
        self.assertEqual(self.attempt(client, "staff", "Staff@123").status_code, 302)

    def test_a_successful_login_clears_the_failures(self):
        client = self.app.test_client()
        for _ in range(4):
            self.attempt(client, "staff", "wrong")
        self.assertEqual(self.attempt(client, "staff", "Staff@123").status_code, 302)
        client.post("/logout", data={"csrf_token": token_from(client.get("/").get_data(as_text=True))})
        for _ in range(4):
            self.assertEqual(self.attempt(client, "staff", "wrong").status_code, 200)   # counting started again from zero

    def test_unknown_usernames_are_limited_too(self):
        client = self.app.test_client()
        for _ in range(5):
            self.attempt(client, "nobody", "x")
        self.assertEqual(self.attempt(client, "nobody", "x").status_code, 429)

    def test_username_case_does_not_help_an_attacker(self):
        client = self.app.test_client()
        for name in ("admin", "ADMIN", "Admin", "aDmin", "admiN"):
            self.attempt(client, name, "wrong")
        self.assertEqual(self.attempt(client, "admin", "Admin@123").status_code, 429)

    def test_limits_can_be_configured(self):
        template = template_db()
        app = create_app({"TESTING": True, "DATABASE": str(self.db_path), "SECRET_KEY": "k", "LOGIN_MAX_ATTEMPTS": 2})
        client = app.test_client()
        for _ in range(2):
            self.attempt(client, "admin", "wrong")
        self.assertEqual(self.attempt(client, "admin", "Admin@123").status_code, 429)
        self.assertTrue(template["path"].exists())

    def test_wrong_current_password_on_the_password_page_is_limited_too(self):
        client = self.app.test_client()
        log_in(client, "staff", "Staff@123")
        token = token_from(client.get("/account/password").get_data(as_text=True))
        data = {"csrf_token": token, "current_password": "wrong", "password": "Better9876", "password_confirm": "Better9876"}
        for _ in range(5):
            self.assertEqual(client.post("/account/password", data=data).status_code, 200)
        self.assertEqual(client.post("/account/password", data=data).status_code, 429)


if __name__ == "__main__":
    unittest.main()
