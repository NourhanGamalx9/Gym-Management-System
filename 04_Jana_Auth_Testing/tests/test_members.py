"""Phase 5 tests: members (search, filters, add, edit, view, delete, permissions)."""
import re
import sqlite3
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.helpers import TODAY, WebTestCase  # noqa: E402
from tests.test_dashboard import expected_member_status  # noqa: E402

VALID = {"first_name": "Mostafa", "last_name": "Elsayed", "phone": "010 9999 8888", "email": "Mostafa@Example.com",
         "gender": "male", "date_of_birth": "1995-03-10", "join_date": TODAY.isoformat(), "trainer_id": "", "notes": ""}


def rows_in(html):
    """Number of member rows in the list page."""
    return len(re.findall(r'<td class="text-nowrap fw-semibold">GYM-', html))


class TestMemberList(WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def test_list_shows_first_page_of_forty(self):
        html = self.html("/members/")
        self.assertEqual(rows_in(html), 15)
        self.assertIn("Showing 1&ndash;15 of 40 members", html)
        page3 = self.html("/members/?page=3")
        self.assertEqual(rows_in(page3), 10)
        self.assertIn("Showing 31&ndash;40 of 40 members", page3)

    def test_bad_page_numbers_do_not_crash(self):
        for page in ("abc", "0", "-3", "999", ""):
            response = self.client.get(f"/members/?page={page}")
            self.assertEqual(response.status_code, 200, page)

    def test_search_by_member_code(self):
        html = self.html("/members/?q=GYM-0012")
        self.assertEqual(rows_in(html), 1)
        self.assertIn("GYM-0012", html)

    def test_search_by_name_is_partial_and_ignores_case(self):
        member = self.conn.execute("SELECT * FROM members WHERE id = 7").fetchone()
        for text in (member["first_name"].lower(), member["last_name"].upper(), member["first_name"][:3],
                     f"{member['first_name']} {member['last_name']}"):
            html = self.html(f"/members/?q={text}")
            self.assertIn(member["member_code"], html, text)
        expected = self.scalar("SELECT COUNT(*) FROM members WHERE first_name || ' ' || last_name LIKE ? "
                               "OR phone LIKE ? OR member_code LIKE ?", (f"%{member['first_name']}%",) * 3)
        self.assertEqual(rows_in(self.html(f"/members/?q={member['first_name']}")), min(expected, 15))

    def test_search_by_phone_with_or_without_spaces(self):
        phone = self.scalar("SELECT phone FROM members WHERE id = 5")
        code = self.scalar("SELECT member_code FROM members WHERE id = 5")
        for text in (phone, phone[:6], f"{phone[:3]} {phone[3:7]} {phone[7:]}", f"{phone[:3]}-{phone[3:]}"):
            self.assertIn(code, self.html(f"/members/?q={text}"), text)

    def test_no_match_message(self):
        html = self.html("/members/?q=zzzzzz")
        self.assertIn("No members match your search", html)
        self.assertEqual(rows_in(html), 0)

    def test_wildcards_and_sql_text_are_just_text(self):
        for text in ("%", "_", "' OR 1=1 --", "\\", "x'; DROP TABLE members; --"):
            response = self.client.get("/members/", query_string={"q": text})
            self.assertEqual(response.status_code, 200, text)
            self.assertEqual(rows_in(response.get_data(as_text=True)), 0, text)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM members"), 40)

    def test_status_filter_matches_independent_calculation(self):
        statuses = expected_member_status(self.conn, TODAY)
        for status in ("active", "expired", "inactive"):
            expected = sorted(m for m, s in statuses.items() if s == status)
            codes = []
            page = 1
            while True:
                html = self.html(f"/members/?status={status}&page={page}")
                codes += re.findall(r'<td class="text-nowrap fw-semibold">(GYM-\d+)</td>', html)
                if f"page={page + 1}" not in html:
                    break
                page += 1
            expected_codes = sorted(self.scalar("SELECT member_code FROM members WHERE id = ?", (m,)) for m in expected)
            self.assertEqual(sorted(codes), expected_codes, status)

    def test_invalid_status_filter_is_ignored(self):
        self.assertIn("of 40 members", self.html("/members/?status=nonsense"))

    def test_trainer_filter_and_unassigned(self):
        trainer_id = self.scalar("SELECT trainer_id FROM members WHERE trainer_id IS NOT NULL LIMIT 1")
        count = self.scalar("SELECT COUNT(*) FROM members WHERE trainer_id = ?", (trainer_id,))
        self.assertIn(f"of {count} members", self.html(f"/members/?trainer={trainer_id}"))
        none = self.scalar("SELECT COUNT(*) FROM members WHERE trainer_id IS NULL")
        self.assertGreater(none, 0)
        self.assertIn(f"of {none} members", self.html("/members/?trainer=none"))

    def test_search_and_filters_combine(self):
        member = self.conn.execute("SELECT * FROM members WHERE id = 3").fetchone()
        status = expected_member_status(self.conn, TODAY)[3]
        html = self.html(f"/members/?q={member['member_code']}&status={status}")
        self.assertEqual(rows_in(html), 1)
        other = "expired" if status != "expired" else "active"
        self.assertEqual(rows_in(self.html(f"/members/?q={member['member_code']}&status={other}")), 0)

    def test_pagination_links_keep_the_filters(self):
        html = self.html("/members/?status=active")
        links = re.findall(r'href="(/members/\?[^"]*page=2[^"]*)"', html)
        self.assertTrue(links)
        self.assertIn("status=active", links[0])

    def test_status_badges_and_dates_shown(self):
        html = self.html("/members/?status=expired")
        self.assertIn("text-bg-danger", html)
        self.assertIn("Ended ", html)
        self.assertIn("Valid until", self.html("/members/?status=active"))
        self.assertIn("No subscription yet", self.html("/members/?status=inactive"))

    def test_buttons_depend_on_role(self):
        self.assertIn('title="Delete"', self.html("/members/"))
        staff = self.app.test_client()
        from tests.helpers import log_in
        log_in(staff, "staff", "Staff@123")
        html = staff.get("/members/").get_data(as_text=True)
        self.assertNotIn('title="Delete"', html)
        self.assertIn('title="Edit"', html)

    def test_database_error_shows_friendly_page(self):
        with mock.patch("app.services.member_service.search_members", side_effect=sqlite3.OperationalError("boom")):
            response = self.client.get("/members/")
        self.assertEqual(response.status_code, 500)
        self.assertIn("Database problem", response.get_data(as_text=True))


class TestAddMember(WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def count(self):
        return self.scalar("SELECT COUNT(*) FROM members")

    def test_form_loads_with_defaults_and_active_trainers_only(self):
        html = self.html("/members/new")
        self.assertIn(f'value="{TODAY.isoformat()}"', html)
        inactive = self.scalar("SELECT first_name FROM trainers WHERE is_active = 0")
        self.assertNotIn(inactive, html)
        self.assertIn("No trainer", html)

    def test_valid_member_is_saved_and_cleaned(self):
        response = self.post("/members/new", VALID)
        self.assertEqual(response.status_code, 302)
        row = self.conn.execute("SELECT * FROM members WHERE phone = '01099998888'").fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["member_code"], "GYM-0041")
        self.assertEqual(row["email"], "mostafa@example.com")
        self.assertIsNone(row["trainer_id"])
        self.assertIsNone(row["notes"])
        self.assertTrue(response.headers["Location"].endswith(f"/members/{row['id']}"))
        self.assertIn("was added with ID GYM-0041", self.html(f"/members/{row['id']}"))

    def test_codes_keep_counting_up(self):
        self.post("/members/new", VALID)
        self.post("/members/new", {**VALID, "phone": "01011112222", "email": ""})
        codes = [r[0] for r in self.conn.execute("SELECT member_code FROM members ORDER BY id DESC LIMIT 2")]
        self.assertEqual(codes, ["GYM-0042", "GYM-0041"])

    def test_code_after_deleting_the_newest_member(self):
        self.post("/members/new", VALID)
        new_id = self.scalar("SELECT id FROM members WHERE phone = '01099998888'")
        self.post(f"/members/{new_id}/delete")
        self.post("/members/new", {**VALID, "phone": "01011112222", "email": ""})
        self.assertEqual(self.scalar("SELECT member_code FROM members WHERE phone = '01011112222'"), "GYM-0041")

    def test_trainer_can_be_assigned(self):
        trainer_id = self.scalar("SELECT id FROM trainers WHERE is_active = 1 LIMIT 1")
        self.post("/members/new", {**VALID, "trainer_id": str(trainer_id)})
        self.assertEqual(self.scalar("SELECT trainer_id FROM members WHERE phone = '01099998888'"), trainer_id)

    def test_staff_can_add_members(self):
        self.client = self.app.test_client()
        self.login("staff")
        self.assertEqual(self.post("/members/new", VALID).status_code, 302)
        self.assertEqual(self.count(), 41)

    def test_invalid_input_is_rejected_with_messages(self):
        existing = self.conn.execute("SELECT first_name, last_name, phone, email FROM members WHERE email IS NOT NULL LIMIT 1").fetchone()
        future = (TODAY + timedelta(days=1)).isoformat()
        cases = [
            ("first_name", "", "First name is required"),
            ("first_name", "Ahmed123", "only letters"),
            ("last_name", "x" * 51, "at most 50"),
            ("phone", "abc", "valid phone"),
            ("phone", "12345", "valid phone"),
            ("phone", existing["phone"], f"belongs to {existing['first_name']} {existing['last_name']}"),
            ("email", "not-an-email", "valid email"),
            ("email", existing["email"], "already belongs to"),
            ("gender", "other", "valid gender"),
            ("gender", "", "valid gender"),
            ("date_of_birth", future, "future"),
            ("date_of_birth", "2024-01-01", "between 12 and 100"),
            ("date_of_birth", "2026-02-30", "valid date"),
            ("join_date", future, "future"),
            ("join_date", "", "Join date is required"),
            ("trainer_id", "9999", "choose a trainer"),
            ("trainer_id", "abc", "choose a trainer"),
            ("notes", "n" * 501, "at most 500"),
        ]
        before = self.count()
        for field, value, message in cases:
            with self.subTest(field=field, value=value[:20]):
                response = self.post("/members/new", {**VALID, field: value})
                html = response.get_data(as_text=True)
                self.assertEqual(response.status_code, 200)
                self.assertIn(message, html)
                self.assertIn("is-invalid", html)
                self.assertIn("Please correct the highlighted fields", html)
                self.assertEqual(self.count(), before)

    def test_inactive_trainer_cannot_be_chosen(self):
        inactive = self.scalar("SELECT id FROM trainers WHERE is_active = 0")
        html = self.post("/members/new", {**VALID, "trainer_id": str(inactive)}).get_data(as_text=True)
        self.assertIn("no longer active", html)

    def test_entered_values_are_kept_after_an_error(self):
        html = self.post("/members/new", {**VALID, "first_name": "Bad1", "last_name": "Keepme"}).get_data(as_text=True)
        self.assertIn('value="Keepme"', html)
        self.assertIn("010 9999 8888", html)

    def test_post_without_csrf_token_is_refused(self):
        before = self.count()
        self.assertEqual(self.post("/members/new", VALID, token=False).status_code, 400)
        self.assertEqual(self.count(), before)

    def test_notes_are_escaped_when_displayed(self):
        evil = "<script>alert('x')</script>"
        self.post("/members/new", {**VALID, "notes": evil})
        member_id = self.scalar("SELECT id FROM members WHERE phone = '01099998888'")
        html = self.html(f"/members/{member_id}")
        self.assertNotIn(evil, html)
        self.assertIn("&lt;script&gt;", html)

    def test_script_in_a_name_is_rejected(self):
        html = self.post("/members/new", {**VALID, "first_name": "<script>"}).get_data(as_text=True)
        self.assertIn("only letters", html)
        self.assertNotIn("<script>alert", html)


class TestEditMember(WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()
        self.member = self.conn.execute("SELECT * FROM members WHERE id = 4").fetchone()
        self.url = "/members/4/edit"

    def form(self, **changes):
        base = {"first_name": self.member["first_name"], "last_name": self.member["last_name"],
                "phone": self.member["phone"], "email": self.member["email"] or "", "gender": self.member["gender"],
                "date_of_birth": self.member["date_of_birth"] or "", "join_date": self.member["join_date"],
                "trainer_id": str(self.member["trainer_id"] or ""), "notes": self.member["notes"] or ""}
        return {**base, **changes}

    def test_form_is_prefilled(self):
        html = self.html(self.url)
        self.assertIn(f'value="{self.member["first_name"]}"', html)
        self.assertIn(f'value="{self.member["phone"]}"', html)
        self.assertIn(self.member["member_code"], html)

    def test_saving_without_changes_works(self):
        """The member's own phone/email must not count as duplicates."""
        response = self.post(self.url, self.form())
        self.assertEqual(response.status_code, 302)

    def test_changes_are_saved(self):
        self.post(self.url, self.form(first_name="Updated", phone="011 2222 3333", notes="New note"))
        row = self.conn.execute("SELECT * FROM members WHERE id = 4").fetchone()
        self.assertEqual((row["first_name"], row["phone"], row["notes"]), ("Updated", "01122223333", "New note"))
        self.assertEqual(row["member_code"], self.member["member_code"])   # the ID never changes

    def test_cannot_take_another_members_phone(self):
        other = self.scalar("SELECT phone FROM members WHERE id = 5")
        html = self.post(self.url, self.form(phone=other)).get_data(as_text=True)
        self.assertIn("already belongs to", html)
        self.assertEqual(self.scalar("SELECT phone FROM members WHERE id = 4"), self.member["phone"])

    def test_trainer_can_be_removed_and_set(self):
        trainer_id = self.scalar("SELECT id FROM trainers WHERE is_active = 1 LIMIT 1")
        self.post(self.url, self.form(trainer_id=str(trainer_id)))
        self.assertEqual(self.scalar("SELECT trainer_id FROM members WHERE id = 4"), trainer_id)
        self.post(self.url, self.form(trainer_id=""))
        self.assertIsNone(self.scalar("SELECT trainer_id FROM members WHERE id = 4"))

    def test_member_keeps_inactive_trainer_but_cannot_pick_another_inactive_one(self):
        inactive = self.scalar("SELECT id FROM trainers WHERE is_active = 0")
        self.conn.execute("UPDATE members SET trainer_id = ? WHERE id = 4", (inactive,))
        self.conn.commit()
        self.member = self.conn.execute("SELECT * FROM members WHERE id = 4").fetchone()
        self.assertEqual(self.post(self.url, self.form(notes="still fine")).status_code, 302)
        self.conn.execute("UPDATE members SET trainer_id = NULL WHERE id = 4")
        self.conn.commit()
        self.assertIn("no longer active", self.post(self.url, self.form(trainer_id=str(inactive))).get_data(as_text=True))

    def test_invalid_edit_shows_errors_and_changes_nothing(self):
        html = self.post(self.url, self.form(email="bad", first_name="")).get_data(as_text=True)
        self.assertIn("valid email", html)
        self.assertIn("First name is required", html)
        self.assertEqual(self.scalar("SELECT first_name FROM members WHERE id = 4"), self.member["first_name"])

    def test_staff_can_edit(self):
        self.client = self.app.test_client()
        self.login("staff")
        self.assertEqual(self.post(self.url, self.form(notes="by staff")).status_code, 302)

    def test_join_date_cannot_be_moved_after_the_first_subscription_or_payment(self):
        """Found by the Phase 8 monkey test: it would leave payments dated before the member joined."""
        row = self.conn.execute("SELECT s.member_id, MIN(s.start_date) AS first FROM subscriptions s GROUP BY s.member_id LIMIT 1").fetchone()
        member = self.conn.execute("SELECT * FROM members WHERE id = ?", (row["member_id"],)).fetchone()
        self.member, self.url = member, f"/members/{member['id']}/edit"
        too_late = (date.fromisoformat(row["first"]) + timedelta(days=1)).isoformat()
        html = self.post(self.url, self.form(join_date=too_late)).get_data(as_text=True)
        self.assertIn("first subscription or payment", html)
        self.assertEqual(self.scalar("SELECT join_date FROM members WHERE id = ?", (member["id"],)), member["join_date"])
        self.assertEqual(self.post(self.url, self.form(join_date=row["first"])).status_code, 302)          # the same day is fine
        earlier = (date.fromisoformat(member["join_date"]) - timedelta(days=5)).isoformat()
        self.assertEqual(self.post(self.url, self.form(join_date=earlier)).status_code, 302)               # earlier is always fine

    def test_missing_member_gives_404(self):
        self.assertEqual(self.client.get("/members/9999/edit").status_code, 404)
        self.assertEqual(self.post("/members/9999/edit", VALID).status_code, 404)

    def test_edit_requires_csrf(self):
        self.assertEqual(self.post(self.url, self.form(notes="x"), token=False).status_code, 400)


class TestMemberDetail(WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def test_detail_shows_profile_subscriptions_and_payments(self):
        member_id = self.scalar("SELECT member_id FROM subscriptions GROUP BY member_id HAVING COUNT(*) >= 3 LIMIT 1")
        member = self.conn.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
        html = self.html(f"/members/{member_id}")
        for text in (member["first_name"], member["last_name"], member["member_code"], member["phone"], "Subscription history", "Payment history"):
            self.assertIn(text, html)
        subs = self.scalar("SELECT COUNT(*) FROM subscriptions WHERE member_id = ?", (member_id,))
        paid = self.scalar("SELECT SUM(amount) FROM payments p JOIN subscriptions s ON s.id = p.subscription_id WHERE s.member_id = ?", (member_id,))
        section = html.split("Subscription history")[1].split("Payment history")[0]
        self.assertEqual(section.count("<tr>") - 1, subs)          # one row per subscription (minus the header row)
        self.assertIn(f"{int(paid):,}", html)

    def test_balance_is_price_minus_payments(self):
        row = self.conn.execute(
            "SELECT s.member_id, s.price_at_purchase - SUM(p.amount) AS balance FROM subscriptions s "
            "JOIN payments p ON p.subscription_id = s.id GROUP BY s.id HAVING balance > 0 LIMIT 1").fetchone()
        self.assertIsNotNone(row, "sample data has a partly paid subscription")
        html = self.html(f"/members/{row['member_id']}")
        self.assertIn("text-danger fw-semibold", html)
        self.assertIn(f"{int(row['balance']):,}", html)

    def test_member_without_subscriptions(self):
        member_id = self.scalar("SELECT id FROM members WHERE id NOT IN (SELECT member_id FROM subscriptions) LIMIT 1")
        html = self.html(f"/members/{member_id}")
        self.assertIn("has not bought a subscription yet", html)
        self.assertIn("No payments recorded", html)
        self.assertIn("Inactive", html)
        self.assertIn(f'/members/{member_id}/delete', html)           # delete is possible

    def test_delete_is_disabled_for_member_with_history(self):
        member_id = self.scalar("SELECT member_id FROM subscriptions LIMIT 1")
        html = self.html(f"/members/{member_id}")
        self.assertIn("cannot be deleted", html)
        self.assertNotIn(f"/members/{member_id}/delete", html)

    def test_staff_does_not_see_delete(self):
        member_id = self.scalar("SELECT id FROM members WHERE id NOT IN (SELECT member_id FROM subscriptions) LIMIT 1")
        self.client = self.app.test_client()
        self.login("staff")
        self.assertNotIn("/delete", self.html(f"/members/{member_id}"))

    def test_trainer_link_and_age(self):
        row = self.conn.execute("SELECT id, trainer_id FROM members WHERE trainer_id IS NOT NULL AND date_of_birth IS NOT NULL LIMIT 1").fetchone()
        html = self.html(f"/members/{row['id']}")
        self.assertIn(f"/trainers/{row['trainer_id']}", html)
        self.assertRegex(html, r"\(\d+ years\)")

    def test_missing_member_gives_404(self):
        response = self.client.get("/members/9999")
        self.assertEqual(response.status_code, 404)
        self.assertIn("Page not found", response.get_data(as_text=True))

    def test_anonymous_is_sent_to_login(self):
        anonymous = self.app.test_client()
        for url in ("/members/", "/members/1", "/members/new", "/members/1/edit"):
            response = anonymous.get(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertIn("/login", response.headers["Location"])


class TestDeleteMember(WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()
        self.free = self.scalar("SELECT id FROM members WHERE id NOT IN (SELECT member_id FROM subscriptions) LIMIT 1")
        self.used = self.scalar("SELECT member_id FROM subscriptions LIMIT 1")

    def test_admin_can_delete_member_without_history(self):
        response = self.post(f"/members/{self.free}/delete")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM members WHERE id = ?", (self.free,)), 0)
        self.assertIn("was deleted", self.html("/members/"))

    def test_member_with_history_cannot_be_deleted(self):
        response = self.post(f"/members/{self.used}/delete", follow_redirects=True)
        html = response.get_data(as_text=True)
        self.assertIn("subscription(s) with payment history", html)   # the friendly rule, not the database fallback
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM members WHERE id = ?", (self.used,)), 1)
        self.assertGreater(self.scalar("SELECT COUNT(*) FROM subscriptions WHERE member_id = ?", (self.used,)), 0)

    def test_staff_cannot_delete(self):
        self.client = self.app.test_client()
        self.login("staff")
        self.assertEqual(self.post(f"/members/{self.free}/delete").status_code, 403)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM members WHERE id = ?", (self.free,)), 1)

    def test_anonymous_cannot_delete(self):
        anonymous = self.app.test_client()
        response = anonymous.post(f"/members/{self.free}/delete")
        self.assertIn(response.status_code, (302, 400))
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM members WHERE id = ?", (self.free,)), 1)

    def test_get_is_not_allowed_and_csrf_is_required(self):
        self.assertEqual(self.client.get(f"/members/{self.free}/delete").status_code, 405)
        self.assertEqual(self.post(f"/members/{self.free}/delete", token=False).status_code, 400)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM members WHERE id = ?", (self.free,)), 1)

    def test_missing_member(self):
        self.assertEqual(self.post("/members/9999/delete").status_code, 404)

    def test_delete_form_asks_for_confirmation(self):
        self.assertIn("data-confirm=", self.html(f"/members/{self.free}"))


if __name__ == "__main__":
    unittest.main()
