"""Phase 4 tests: dashboard numbers, layout, navigation and display helpers.

Every number is re-calculated independently in Python from the raw tables,
so the tests check the SQL in dashboard_service rather than repeating it.
"""
import json
import re
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from unittest import mock  # noqa: E402

from flask import Blueprint  # noqa: E402

from app import create_app  # noqa: E402
from app.db import connect, init_db  # noqa: E402
from app.models.user import hash_password  # noqa: E402
from app.services import dashboard_service  # noqa: E402
from app.services.dashboard_service import monthly_revenue  # noqa: E402
from app.utils import formatting, navigation  # noqa: E402
from app.utils.navigation import ALL_ROLES, NAV_ITEMS  # noqa: E402
from app.utils.dates import to_date  # noqa: E402
from scripts.seed_database import seed_database  # noqa: E402
from tests.helpers import log_in  # noqa: E402

TODAY = date.today()


def expected_member_status(conn, today):
    """{member_id: 'active'|'expired'|'inactive'} calculated in plain Python."""
    subs = {}
    for row in conn.execute("SELECT member_id, start_date, end_date FROM subscriptions"):
        subs.setdefault(row["member_id"], []).append((to_date(row["start_date"]), to_date(row["end_date"])))
    result = {}
    for member in conn.execute("SELECT id FROM members"):
        mine = subs.get(member["id"], [])
        if any(start <= today <= end for start, end in mine):
            result[member["id"]] = "active"
        elif any(end < today for _, end in mine):
            result[member["id"]] = "expired"
        else:
            result[member["id"]] = "inactive"
    return result


def expected_expiring(conn, today):
    """Current subscriptions ending within 7 days that have not been renewed."""
    rows = conn.execute("SELECT id, member_id, start_date, end_date FROM subscriptions").fetchall()
    found = []
    for row in rows:
        start, end = to_date(row["start_date"]), to_date(row["end_date"])
        if start <= today <= end <= today + timedelta(days=7):
            renewed = any(r["member_id"] == row["member_id"] and to_date(r["start_date"]) > end for r in rows)
            if not renewed:
                found.append(row["id"])
    return found


class DashboardTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmp.name) / "dash.db"
        cls.summary = seed_database(cls.db_path, today=TODAY, reset=True)
        cls.app = create_app({"TESTING": True, "DATABASE": str(cls.db_path), "SECRET_KEY": "test"})

        # A made-up section, to prove that the sidebar shows a menu item only when its page exists.
        fake = Blueprint("fakesection", __name__)
        fake.add_url_rule("/fake", "index", lambda: "fake page")
        cls.app.register_blueprint(fake)
        cls.fake_menu = NAV_ITEMS + [
            {"label": "Fake Section", "endpoint": "fakesection.index", "icon": "bi-star", "roles": ALL_ROLES},
            {"label": "Missing Section", "endpoint": "missing.index", "icon": "bi-x", "roles": ALL_ROLES}]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.client = self.app.test_client()
        self.conn = connect(self.db_path)

    def tearDown(self):
        self.conn.close()

    def get_data(self, today=TODAY):
        with self.app.test_request_context():
            return dashboard_service.get_dashboard_data(today)

    def page(self, username="admin", password="Admin@123", url="/"):
        log_in(self.client, username, password)
        return self.client.get(url).get_data(as_text=True)


class TestDashboardNumbers(DashboardTestCase):
    def test_member_counts_match_independent_calculation(self):
        statuses = expected_member_status(self.conn, TODAY)
        stats = self.get_data()["stats"]
        self.assertEqual(stats["total_members"], len(statuses))
        self.assertEqual(stats["active_members"], list(statuses.values()).count("active"))
        self.assertEqual(stats["expired_members"], list(statuses.values()).count("expired"))
        self.assertEqual(stats["never_subscribed"], list(statuses.values()).count("inactive"))
        self.assertEqual(stats["inactive_members"], stats["expired_members"] + stats["never_subscribed"])
        self.assertEqual(stats["active_members"] + stats["inactive_members"], stats["total_members"])

    def test_sample_data_gives_a_useful_mix(self):
        stats = self.get_data()["stats"]
        self.assertEqual(stats["total_members"], 40)
        self.assertGreaterEqual(stats["active_members"], 15)
        self.assertGreaterEqual(stats["expired_members"], 5)
        self.assertGreaterEqual(stats["never_subscribed"], 3)

    def test_expiring_soon_excludes_renewed_members(self):
        data = self.get_data()
        expected = expected_expiring(self.conn, TODAY)
        self.assertEqual(data["stats"]["expiring_soon"], len(expected))
        self.assertGreaterEqual(len(expected), 3)
        shown = {row["id"] for row in data["expiring_soon"]}
        self.assertTrue(shown <= set(expected))
        days = [row["days_left"] for row in data["expiring_soon"]]
        self.assertEqual(days, sorted(days))
        self.assertTrue(all(0 <= d <= 7 for d in days))

    def test_revenue_matches_payments(self):
        stats = self.get_data()["stats"]
        self.assertEqual(stats["total_revenue"], self.summary["revenue"])
        month_start = TODAY.replace(day=1).isoformat()
        month_sum = sum(r["amount"] for r in self.conn.execute(
            "SELECT amount FROM payments WHERE payment_date >= ?", (month_start,)))
        self.assertEqual(stats["month_revenue"], month_sum)

    def test_recent_payments_are_newest_first(self):
        payments = self.get_data()["recent_payments"]
        self.assertEqual(len(payments), 8)
        dates = [p["payment_date"] for p in payments]
        self.assertEqual(dates, sorted(dates, reverse=True))
        newest = self.conn.execute("SELECT MAX(payment_date) FROM payments").fetchone()[0]
        self.assertEqual(dates[0], newest)
        self.assertTrue({"first_name", "last_name", "member_code", "plan_name", "method", "amount"} <= set(payments[0]))

    def test_recent_registrations_are_newest_first_with_correct_status(self):
        members = self.get_data()["recent_members"]
        self.assertEqual(len(members), 6)
        joined = [m["join_date"] for m in members]
        self.assertEqual(joined, sorted(joined, reverse=True))
        statuses = expected_member_status(self.conn, TODAY)
        for member in members:
            self.assertEqual(member["status"], statuses[member["id"]])

    def test_chart_data(self):
        data = self.get_data()
        charts, stats = data["charts"], data["stats"]
        self.assertEqual(len(charts["revenue"]["labels"]), 12)
        self.assertEqual(charts["revenue"]["labels"][-1], TODAY.strftime("%b %y"))
        self.assertEqual(charts["status"]["values"],
                         [stats["active_members"], stats["expired_members"], stats["never_subscribed"]])
        # every current subscription is counted exactly once in the plan chart
        current = self.conn.execute("SELECT COUNT(*) FROM subscriptions WHERE start_date <= ? AND end_date >= ?",
                                    (TODAY.isoformat(), TODAY.isoformat())).fetchone()[0]
        self.assertEqual(sum(charts["plans"]["values"]), current)

    def test_monthly_revenue_sum_equals_payments_in_window(self):
        year, month = TODAY.year, TODAY.month - 11      # first month shown = 11 months ago
        if month <= 0:
            year, month = year - 1, month + 12
        window_start = date(year, month, 1).isoformat()
        expected = self.conn.execute("SELECT COALESCE(SUM(amount), 0) FROM payments WHERE payment_date >= ?",
                                     (window_start,)).fetchone()[0]
        values = self.get_data()["charts"]["revenue"]["values"]
        self.assertEqual(sum(values), expected)
        self.assertLess(expected, self.summary["revenue"])   # older months are left out
        self.assertTrue(all(v >= 0 for v in values))

    def test_monthly_revenue_crosses_year_boundary(self):
        with self.app.test_request_context():
            from app.db import get_db
            result = monthly_revenue(get_db(), date(2027, 1, 15))
        self.assertEqual(result["labels"][0], "Feb 26")
        self.assertEqual(result["labels"][-1], "Jan 27")
        self.assertEqual(len(set(result["labels"])), 12)


class TestEmptyDatabase(unittest.TestCase):
    """A brand-new database with no members or payments must not crash."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmp.name) / "empty.db"
        init_db(cls.db_path)
        with closing(connect(cls.db_path)) as conn:
            conn.execute("INSERT INTO users (username, password_hash, full_name, role) VALUES ('admin', ?, 'Admin User', 'admin')",
                         (hash_password("Admin@123"),))
            conn.commit()
        cls.app = create_app({"TESTING": True, "DATABASE": str(cls.db_path), "SECRET_KEY": "test"})

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_empty_dashboard_renders(self):
        client = self.app.test_client()
        log_in(client, "admin", "Admin@123")
        response = client.get("/")
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("No payments recorded yet", html)
        self.assertIn("No members registered yet", html)
        data = json.loads(re.search(r'id="dashboard-data">(.*?)</script>', html, re.S).group(1))
        self.assertEqual(sum(data["charts"]["revenue"]["values"]), 0)
        self.assertEqual(len(data["charts"]["revenue"]["labels"]), 12)


class TestDashboardPage(DashboardTestCase):
    def test_both_roles_can_open_dashboard(self):
        for user, password in (("admin", "Admin@123"), ("staff", "Staff@123")):
            client = self.app.test_client()
            log_in(client, user, password)
            self.assertEqual(client.get("/").status_code, 200, user)

    def test_page_shows_real_numbers_and_sections(self):
        html = self.page()
        for text in ("Total members", "Active members", "Expired / inactive", "Expiring soon", "Total revenue (EGP)",
                     "Monthly revenue", "Membership status", "Recent payments", "Recent registrations",
                     f"{self.summary['revenue']:,}"):
            self.assertIn(text, html)
        for canvas in ("revenueChart", "statusChart", "planChart"):
            self.assertIn(f'id="{canvas}"', html)

    def test_chart_json_is_valid_and_matches_service(self):
        html = self.page()
        data = json.loads(re.search(r'id="dashboard-data">(.*?)</script>', html, re.S).group(1))
        self.assertEqual(data["currency"], "EGP")
        self.assertEqual(data["charts"], self.get_data()["charts"])

    def test_names_are_escaped_everywhere(self):
        evil = '<script>alert("x")</script>'
        self.conn.execute(
            "INSERT INTO members (member_code, first_name, last_name, phone, gender, join_date) VALUES ('GYM-X', ?, 'Tester', '01000000099', 'male', ?)",
            (evil, (TODAY + timedelta(days=1)).isoformat()))
        self.conn.commit()
        try:
            html = self.page()
            self.assertNotIn(evil, html)
            self.assertIn("&lt;script&gt;", html)
        finally:
            self.conn.execute("DELETE FROM members WHERE member_code = 'GYM-X'")
            self.conn.commit()

    def test_sidebar_and_top_bar(self):
        html = self.page()
        self.assertIn('class="sidebar-link active"', html)
        self.assertIn("Gym Administrator", html)
        self.assertIn('action="/logout"', html)
        self.assertEqual(html.count('name="csrf_token"'), 1)  # logout form only

    def test_sidebar_shows_pages_that_exist(self):
        html = self.page()
        for present in ("Dashboard", "Members", "Trainers", "Membership Plans", "Subscriptions", "Payments", "Reports"):
            self.assertIn(f"<span>{present}</span>", html)   # all the real sections exist now
        with mock.patch.object(navigation, "NAV_ITEMS", self.fake_menu):
            html = self.client.get("/").get_data(as_text=True)
        self.assertIn("<span>Fake Section</span>", html)          # its page exists -> shown
        self.assertNotIn("Missing Section", html)                  # its page does not exist -> never a dead link

    def test_every_internal_link_works(self):
        html = self.page()
        links = set(re.findall(r'href="(/[^"]*)"', html))
        self.assertGreaterEqual(len(links), 4)
        for link in links:
            with self.subTest(link=link):
                self.assertLess(self.client.get(link).status_code, 400)

    def test_works_offline_no_external_urls(self):
        html = self.page()
        external = re.findall(r'(?:src|href)="(https?://[^"]+)"', html)
        self.assertEqual(external, [])
        for path in ("/static/vendor/bootstrap/bootstrap.min.css", "/static/vendor/bootstrap/bootstrap.bundle.min.js",
                     "/static/vendor/bootstrap-icons/bootstrap-icons.min.css",
                     "/static/vendor/bootstrap-icons/fonts/bootstrap-icons.woff2",
                     "/static/vendor/chartjs/chart.umd.min.js", "/static/js/app.js", "/static/js/dashboard.js",
                     "/static/css/app.css", "/static/images/favicon.svg"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                response.close()

    def test_error_page_uses_layout_when_logged_in_and_plain_when_not(self):
        anonymous = self.client.get("/missing").get_data(as_text=True)
        self.assertIn("Page not found", anonymous)
        self.assertNotIn('id="sidebar"', anonymous)
        log_in(self.client, "staff", "Staff@123")
        logged_in = self.client.get("/missing")
        self.assertEqual(logged_in.status_code, 404)
        self.assertIn('id="sidebar"', logged_in.get_data(as_text=True))

    def test_403_page_for_staff_is_styled(self):
        self.app.add_url_rule("/_t/admin", "t_admin_only", __import__("app.utils.decorators", fromlist=["x"]).admin_required(lambda: "x"))
        log_in(self.client, "staff", "Staff@123")
        response = self.client.get("/_t/admin")
        self.assertEqual(response.status_code, 403)
        self.assertIn("Access denied", response.get_data(as_text=True))


class TestFormatting(unittest.TestCase):
    def test_money_and_numbers(self):
        self.assertEqual(formatting.money(72475), "72,475 EGP")
        self.assertEqual(formatting.money(1234.5), "1,234.50 EGP")
        self.assertEqual(formatting.money(None), "0 EGP")
        self.assertEqual(formatting.amount(1050.0), "1,050")
        self.assertEqual(formatting.number(1234567), "1,234,567")

    def test_dates(self):
        self.assertEqual(formatting.fmt_date("2026-11-08"), "8 Nov 2026")
        self.assertEqual(formatting.fmt_date(date(2026, 1, 31)), "31 Jan 2026")
        self.assertEqual(formatting.fmt_date(None), "-")

    def test_text_helpers(self):
        self.assertEqual(formatting.label("bank_transfer"), "Bank transfer")
        self.assertEqual(formatting.initials("Gym Administrator"), "GA")
        self.assertEqual(formatting.initials("Madonna"), "M")
        self.assertEqual(formatting.initials(""), "?")
        self.assertEqual(formatting.days_left_text(0), "Today")
        self.assertEqual(formatting.days_left_text(1), "Tomorrow")
        self.assertEqual(formatting.days_left_text(5), "In 5 days")


if __name__ == "__main__":
    unittest.main()
