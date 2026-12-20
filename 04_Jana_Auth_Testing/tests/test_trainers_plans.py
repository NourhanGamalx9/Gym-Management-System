"""Phase 5 tests: trainers and membership plans (CRUD, search, filters, permissions)."""
import re
import sys
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.helpers import TODAY, WebTestCase  # noqa: E402

TRAINER = {"first_name": "Hadeer", "last_name": "Saleh", "phone": "010 5555 6666", "email": "Hadeer@Example.com",
           "specialization": "Pilates", "hire_date": TODAY.isoformat(), "is_active": "1"}
PLAN = {"name": "Weekend Pass", "duration_days": "14", "price": "250.50", "is_active": "1"}


class TestTrainerViews(WebTestCase):
    def test_list_shows_all_trainers_with_member_counts(self):
        self.login()
        html = self.html("/trainers/")
        self.assertIn("6 trainers shown", html)
        for row in self.conn.execute("SELECT id, first_name, (SELECT COUNT(*) FROM members WHERE trainer_id = trainers.id) n FROM trainers"):
            self.assertIn(row["first_name"], html)
            self.assertRegex(html, rf'<td class="text-end">{row["n"]}</td>')

    def test_search(self):
        self.login()
        self.assertIn("1 trainer shown", self.html("/trainers/?q=crossfit"))           # specialization, any case
        self.assertIn("1 trainer shown", self.html("/trainers/?q=Soliman"))            # name
        phone = self.scalar("SELECT phone FROM trainers WHERE id = 1")
        self.assertIn("Kamel", self.html(f"/trainers/?q={phone}"))                      # phone
        self.assertIn("No trainers match", self.html("/trainers/?q=nobody"))
        self.assertIn("No trainers match", self.html("/trainers/?q=%25"))               # % is just text

    def test_status_filter(self):
        self.login()
        self.assertIn("5 trainers shown", self.html("/trainers/?status=active"))
        html = self.html("/trainers/?status=inactive")
        self.assertIn("1 trainer shown", html)
        self.assertIn("Ashour", html)

    def test_staff_can_view_but_sees_no_management_buttons(self):
        self.login("staff")
        html = self.html("/trainers/")
        self.assertIn("Kamel", html)
        for hidden in ("Add trainer", 'title="Edit"', 'title="Delete"'):
            self.assertNotIn(hidden, html)
        self.assertEqual(self.client.get("/trainers/1").status_code, 200)

    def test_admin_sees_management_buttons(self):
        self.login()
        html = self.html("/trainers/")
        for shown in ("Add trainer", 'title="Edit"', 'title="Delete"'):
            self.assertIn(shown, html)

    def test_detail_lists_assigned_members(self):
        self.login()
        trainer_id = self.scalar("SELECT trainer_id FROM members GROUP BY trainer_id ORDER BY COUNT(*) DESC LIMIT 1")
        html = self.html(f"/trainers/{trainer_id}")
        codes = [r[0] for r in self.conn.execute("SELECT member_code FROM members WHERE trainer_id = ?", (trainer_id,))]
        for code in codes:
            self.assertIn(code, html)
        self.assertIn(f"Assigned members</dt><dd>{len(codes)}</dd>", html)

    def test_detail_missing_gives_404(self):
        self.login()
        self.assertEqual(self.client.get("/trainers/9999").status_code, 404)


class TestTrainerManagement(WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def test_create_valid(self):
        response = self.post("/trainers/new", TRAINER)
        self.assertEqual(response.status_code, 302)
        row = self.conn.execute("SELECT * FROM trainers WHERE first_name = 'Hadeer'").fetchone()
        self.assertEqual((row["phone"], row["email"], row["is_active"]), ("01055556666", "hadeer@example.com", 1))
        self.assertIn("was added", self.html(f"/trainers/{row['id']}"))

    def test_create_inactive(self):
        data = {k: v for k, v in TRAINER.items() if k != "is_active"}
        self.post("/trainers/new", data)
        self.assertEqual(self.scalar("SELECT is_active FROM trainers WHERE first_name = 'Hadeer'"), 0)

    def test_invalid_trainer_input(self):
        existing = self.conn.execute("SELECT phone, email FROM trainers WHERE email IS NOT NULL LIMIT 1").fetchone()
        cases = [("first_name", "", "First name is required"), ("last_name", "L4", "only letters"),
                 ("phone", "x", "valid phone"), ("phone", existing["phone"], "already has this phone"),
                 ("email", "bad", "valid email"), ("email", existing["email"], "already has this email"),
                 ("specialization", "", "Specialization is required"), ("specialization", "s" * 61, "at most 60"),
                 ("hire_date", (TODAY + timedelta(days=1)).isoformat(), "future"), ("hire_date", "2026-02-30", "valid date")]
        before = self.scalar("SELECT COUNT(*) FROM trainers")
        for field, value, message in cases:
            with self.subTest(field=field, value=value[:15]):
                response = self.post("/trainers/new", {**TRAINER, field: value})
                self.assertEqual(response.status_code, 200)
                self.assertIn(message, response.get_data(as_text=True))
                self.assertEqual(self.scalar("SELECT COUNT(*) FROM trainers"), before)

    def test_edit_and_deactivate(self):
        trainer = self.conn.execute("SELECT * FROM trainers WHERE id = 2").fetchone()
        data = {"first_name": trainer["first_name"], "last_name": trainer["last_name"], "phone": trainer["phone"],
                "email": trainer["email"] or "", "specialization": "Nutrition", "hire_date": trainer["hire_date"]}
        response = self.post("/trainers/2/edit", data)            # no is_active sent -> becomes inactive
        self.assertEqual(response.status_code, 302)
        row = self.conn.execute("SELECT * FROM trainers WHERE id = 2").fetchone()
        self.assertEqual((row["specialization"], row["is_active"]), ("Nutrition", 0))

    def test_edit_form_prefilled_and_own_phone_allowed(self):
        html = self.html("/trainers/1/edit")
        phone = self.scalar("SELECT phone FROM trainers WHERE id = 1")
        self.assertIn(f'value="{phone}"', html)
        self.assertIn('checked', html)
        data = {"first_name": "Mostafa", "last_name": "Kamel", "phone": phone, "email": "", "specialization": "Strength",
                "hire_date": self.scalar("SELECT hire_date FROM trainers WHERE id = 1"), "is_active": "1"}
        self.assertEqual(self.post("/trainers/1/edit", data).status_code, 302)

    def test_delete_unassigns_members_but_keeps_them(self):
        trainer_id = self.scalar("SELECT trainer_id FROM members GROUP BY trainer_id ORDER BY COUNT(*) DESC LIMIT 1")
        count = self.scalar("SELECT COUNT(*) FROM members WHERE trainer_id = ?", (trainer_id,))
        members_before = self.scalar("SELECT COUNT(*) FROM members")
        response = self.post(f"/trainers/{trainer_id}/delete", follow_redirects=True)
        self.assertIn(f"{count} member(s) now have no trainer", response.get_data(as_text=True))
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM trainers WHERE id = ?", (trainer_id,)), 0)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM members"), members_before)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM members WHERE trainer_id = ?", (trainer_id,)), 0)

    def test_delete_asks_for_confirmation_and_mentions_members(self):
        trainer_id = self.scalar("SELECT trainer_id FROM members GROUP BY trainer_id ORDER BY COUNT(*) DESC LIMIT 1")
        self.assertRegex(self.html(f"/trainers/{trainer_id}"), r'data-confirm="[^"]*member\(s\) will have no trainer')

    def test_staff_is_blocked_from_every_management_action(self):
        self.client = self.app.test_client()
        self.login("staff")
        before = self.scalar("SELECT COUNT(*) FROM trainers")
        self.assertEqual(self.client.get("/trainers/new").status_code, 403)
        self.assertEqual(self.client.get("/trainers/1/edit").status_code, 403)
        self.assertEqual(self.post("/trainers/new", TRAINER).status_code, 403)
        self.assertEqual(self.post("/trainers/1/edit", TRAINER).status_code, 403)
        self.assertEqual(self.post("/trainers/1/delete").status_code, 403)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM trainers"), before)
        self.assertEqual(self.scalar("SELECT first_name FROM trainers WHERE id = 1"), "Mostafa")

    def test_anonymous_is_sent_to_login(self):
        anonymous = self.app.test_client()
        for url in ("/trainers/", "/trainers/1", "/trainers/new", "/trainers/1/edit"):
            self.assertEqual(anonymous.get(url).status_code, 302, url)

    def test_csrf_required_and_get_delete_not_allowed(self):
        self.assertEqual(self.post("/trainers/new", TRAINER, token=False).status_code, 400)
        self.assertEqual(self.post("/trainers/1/delete", token=False).status_code, 400)
        self.assertEqual(self.client.get("/trainers/1/delete").status_code, 405)

    def test_missing_trainer(self):
        self.assertEqual(self.client.get("/trainers/9999/edit").status_code, 404)
        self.assertEqual(self.post("/trainers/9999/delete").status_code, 404)


class TestPlanViews(WebTestCase):
    def test_all_plans_are_displayed_with_prices_and_counts(self):
        self.login()
        html = self.html("/plans/")
        for row in self.conn.execute("SELECT name, duration_days FROM membership_plans"):
            self.assertIn(row["name"], html)
        self.assertIn("1,900", html)
        self.assertIn("365 days (1 year)", html)
        self.assertEqual(html.count("plan-card h-100"), 6)
        sold = self.scalar("SELECT COUNT(*) FROM subscriptions WHERE plan_id = 1")
        self.assertIn(f"{sold} sold in total", html)

    def test_filters(self):
        self.login()
        self.assertEqual(self.html("/plans/?status=active").count("plan-card h-100"), 5)
        inactive = self.html("/plans/?status=inactive")
        self.assertEqual(inactive.count("plan-card h-100"), 1)
        self.assertIn("Summer Special", inactive)

    def test_inactive_plans_are_marked(self):
        self.login()
        self.assertIn("plan-inactive", self.html("/plans/"))

    def test_staff_sees_plans_without_buttons(self):
        self.login("staff")
        html = self.html("/plans/")
        self.assertIn("Monthly Basic", html)
        for hidden in ("Create plan", "Deactivate", "Edit", "Delete"):
            self.assertNotIn(hidden, html)


class TestPlanManagement(WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def test_create_valid(self):
        self.assertEqual(self.post("/plans/new", PLAN).status_code, 302)
        row = self.conn.execute("SELECT * FROM membership_plans WHERE name = 'Weekend Pass'").fetchone()
        self.assertEqual((row["duration_days"], row["price"], row["is_active"]), (14, 250.5, 1))
        self.assertIn("Weekend Pass", self.html("/plans/"))

    def test_invalid_plan_input(self):
        cases = [("name", "", "Plan name is required"), ("name", "n" * 51, "at most 50"),
                 ("name", "monthly basic", "already exists"), ("name", "  MONTHLY   BASIC ", "already exists"),
                 ("duration_days", "0", "between 1 and 1,095"), ("duration_days", "1096", "between 1 and 1,095"),
                 ("duration_days", "abc", "whole number"), ("duration_days", "", "Duration is required"),
                 ("duration_days", "3.5", "whole number"),
                 ("price", "0", "greater than zero"), ("price", "-5", "at most 2 decimals"), ("price", "abc", "at most 2 decimals"),
                 ("price", "1.234", "at most 2 decimals"), ("price", "", "Price is required"), ("price", "5000000", "cannot be more than")]
        before = self.scalar("SELECT COUNT(*) FROM membership_plans")
        for field, value, message in cases:
            with self.subTest(field=field, value=value[:15]):
                response = self.post("/plans/new", {**PLAN, field: value})
                self.assertEqual(response.status_code, 200)
                self.assertIn(message, response.get_data(as_text=True))
                self.assertEqual(self.scalar("SELECT COUNT(*) FROM membership_plans"), before)

    def test_edit_changes_plan_but_not_old_subscriptions(self):
        old = self.conn.execute("SELECT id, start_date, end_date, price_at_purchase FROM subscriptions WHERE plan_id = 1 ORDER BY id").fetchall()
        response = self.post("/plans/1/edit", {"name": "Monthly Basic", "duration_days": "31", "price": "450", "is_active": "1"})
        self.assertEqual(response.status_code, 302)
        row = self.conn.execute("SELECT * FROM membership_plans WHERE id = 1").fetchone()
        self.assertEqual((row["duration_days"], row["price"]), (31, 450))
        new = self.conn.execute("SELECT id, start_date, end_date, price_at_purchase FROM subscriptions WHERE plan_id = 1 ORDER BY id").fetchall()
        self.assertEqual([tuple(r) for r in old], [tuple(r) for r in new])

    def test_edit_keeps_own_name(self):
        self.assertEqual(self.post("/plans/2/edit", {"name": "Student Monthly", "duration_days": "30", "price": "320", "is_active": "1"}).status_code, 302)

    def test_edit_cannot_take_another_plans_name(self):
        html = self.post("/plans/2/edit", {"name": "annual", "duration_days": "30", "price": "300", "is_active": "1"}).get_data(as_text=True)
        self.assertIn("already exists", html)

    def test_edit_form_shows_warning_and_values(self):
        html = self.html("/plans/3/edit")
        self.assertIn("apply to <strong>new</strong> subscriptions only", html)
        self.assertIn('value="Quarterly"', html)
        self.assertIn('value="1050', html)

    def test_toggle_active(self):
        self.post("/plans/1/toggle")
        self.assertEqual(self.scalar("SELECT is_active FROM membership_plans WHERE id = 1"), 0)
        self.post("/plans/1/toggle")
        self.assertEqual(self.scalar("SELECT is_active FROM membership_plans WHERE id = 1"), 1)
        self.post("/plans/6/toggle")
        self.assertEqual(self.scalar("SELECT is_active FROM membership_plans WHERE id = 6"), 1)

    def test_used_plan_cannot_be_deleted(self):
        response = self.post("/plans/1/delete", follow_redirects=True)
        self.assertIn("cannot be deleted", response.get_data(as_text=True))
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM membership_plans WHERE id = 1"), 1)
        self.assertNotIn("/plans/1/delete", self.html("/plans/"))        # no delete button for used plans

    def test_unused_plan_can_be_deleted(self):
        self.post("/plans/new", PLAN)
        plan_id = self.scalar("SELECT id FROM membership_plans WHERE name = 'Weekend Pass'")
        self.assertIn(f"/plans/{plan_id}/delete", self.html("/plans/"))
        response = self.post(f"/plans/{plan_id}/delete", follow_redirects=True)
        self.assertIn("was deleted", response.get_data(as_text=True))
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM membership_plans WHERE id = ?", (plan_id,)), 0)

    def test_staff_is_blocked_from_every_management_action(self):
        self.client = self.app.test_client()
        self.login("staff")
        self.assertEqual(self.client.get("/plans/new").status_code, 403)
        self.assertEqual(self.client.get("/plans/1/edit").status_code, 403)
        self.assertEqual(self.post("/plans/new", PLAN).status_code, 403)
        self.assertEqual(self.post("/plans/1/edit", PLAN).status_code, 403)
        self.assertEqual(self.post("/plans/1/toggle").status_code, 403)
        self.assertEqual(self.post("/plans/1/delete").status_code, 403)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM membership_plans"), 6)
        self.assertEqual(self.scalar("SELECT is_active FROM membership_plans WHERE id = 1"), 1)

    def test_csrf_and_methods(self):
        self.assertEqual(self.post("/plans/new", PLAN, token=False).status_code, 400)
        self.assertEqual(self.post("/plans/1/toggle", token=False).status_code, 400)
        self.assertEqual(self.client.get("/plans/1/toggle").status_code, 405)
        self.assertEqual(self.client.get("/plans/1/delete").status_code, 405)

    def test_missing_plan(self):
        self.assertEqual(self.client.get("/plans/9999/edit").status_code, 404)
        self.assertEqual(self.post("/plans/9999/toggle").status_code, 404)

    def test_anonymous_is_sent_to_login(self):
        anonymous = self.app.test_client()
        for url in ("/plans/", "/plans/new", "/plans/1/edit"):
            self.assertEqual(anonymous.get(url).status_code, 302, url)


class TestNavigationAfterPhase5(WebTestCase):
    def test_sidebar_now_lists_the_new_sections_and_every_link_works(self):
        self.login()
        html = self.html("/")
        for name in ("Members", "Trainers", "Membership Plans"):
            self.assertIn(f"<span>{name}</span>", html)
        for link in set(re.findall(r'href="(/[^"]*)"', html)):
            response = self.client.get(link)
            self.assertLess(response.status_code, 400, link)
            response.close()

    def test_dashboard_names_link_to_member_pages(self):
        self.login()
        html = self.html("/")
        links = re.findall(r'href="(/members/\d+)"', html)
        self.assertGreaterEqual(len(links), 5)
        self.assertEqual(self.client.get(links[0]).status_code, 200)


if __name__ == "__main__":
    unittest.main()
