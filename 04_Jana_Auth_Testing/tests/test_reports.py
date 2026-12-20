"""Phase 7 tests: Membership and Revenue reports, charts data, CSV export, permissions.

Every figure is recalculated independently in plain Python from the raw tables and
compared with what the report service (SQL) and the pages show.
"""
import calendar
import csv
import io
import json
import re
import sys
import tempfile
import unittest
from collections import defaultdict
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.db import connect, init_db  # noqa: E402
from app.models.user import hash_password  # noqa: E402
from app.services import dashboard_service, report_service  # noqa: E402
from app.utils.csv_export import safe_cell  # noqa: E402
from app.utils.dates import month_keys, subscription_status, to_date  # noqa: E402
from tests.helpers import TODAY, WebTestCase, log_in  # noqa: E402
from tests.test_dashboard import expected_member_status  # noqa: E402


# ---------------------------------------------------------------------------
# Independent calculations (plain Python, no SQL tricks shared with the app)
# ---------------------------------------------------------------------------
def subscriptions(conn):
    return [{"id": r["id"], "member": r["member_id"], "plan": r["plan_id"], "start": to_date(r["start_date"]),
             "end": to_date(r["end_date"]), "price": r["price_at_purchase"]}
            for r in conn.execute("SELECT * FROM subscriptions")]


def expected_expiring_ids(conn, today, days):
    subs = subscriptions(conn)
    return sorted(s["id"] for s in subs
                  if s["start"] <= today <= s["end"] <= today + timedelta(days=days)
                  and not any(o["member"] == s["member"] and o["start"] > s["end"] for o in subs))


def expected_lapsed_members(conn, today, days):
    by_member = defaultdict(list)
    for s in subscriptions(conn):
        by_member[s["member"]].append(s)
    return sorted(m for m, subs in by_member.items()
                  if not any(s["end"] >= today for s in subs) and max(s["end"] for s in subs) >= today - timedelta(days=days))


def expected_renewal(conn, today):
    subs = subscriptions(conn)
    ended = [s for s in subs if today - timedelta(days=90) <= s["end"] < today]
    renewed = [s for s in ended if any(o["member"] == s["member"] and o["start"] > s["end"] for o in subs)]
    return len(ended), len(renewed)


def month_start(today, back):
    index = today.year * 12 + today.month - 1 - back
    return date(index // 12, index % 12 + 1, 1)


def expected_preset(preset, today, first_payment=None):
    if preset == "this_month":
        return today.replace(day=1), today
    if preset == "last_month":
        start = month_start(today, 1)
        return start, date(start.year, start.month, calendar.monthrange(start.year, start.month)[1])
    if preset == "last_3_months":
        return month_start(today, 2), today
    if preset == "last_12_months":
        return month_start(today, 11), today
    if preset == "this_year":
        return date(today.year, 1, 1), today
    return first_payment, today


def payments_in(conn, start, end):
    return [{"id": r["id"], "date": to_date(r["payment_date"]), "amount": r["amount"], "method": r["method"],
             "plan": r["plan_name"]} for r in conn.execute(
        "SELECT p.id, p.payment_date, p.amount, p.method, pl.name AS plan_name FROM payments p "
        "JOIN subscriptions s ON s.id = p.subscription_id JOIN membership_plans pl ON pl.id = s.plan_id")
        if start <= to_date(r["payment_date"]) <= end]


def parse_csv(response):
    text = response.get_data(as_text=True)
    assert text.startswith("\ufeff"), "CSV must start with a BOM so Excel reads UTF-8"
    return list(csv.reader(io.StringIO(text[1:])))


class ReportTestCase(WebTestCase):
    def call(self, function, *args, **kwargs):
        """Run a report-service function inside an app context (it needs the database)."""
        with self.app.test_request_context():
            return function(*args, **kwargs)

    def membership(self, expiring=7, lapsed=30):
        return self.call(report_service.membership_report, TODAY, expiring, lapsed)

    def revenue(self, start, end):
        return self.call(report_service.revenue_report, start, end, TODAY)

    def chart_data(self, url):
        html = self.html(url)
        return json.loads(re.search(r'id="report-data">(.*?)</script>', html, re.S).group(1))


# ===========================================================================
class TestMembershipReportNumbers(ReportTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def test_status_counts_match_independent_calculation(self):
        statuses = list(expected_member_status(self.conn, TODAY).values())
        stats = self.membership()["stats"]
        self.assertEqual(stats["total_members"], len(statuses))
        self.assertEqual(stats["active"], statuses.count("active"))
        self.assertEqual(stats["expired"], statuses.count("expired"))
        self.assertEqual(stats["never_subscribed"], statuses.count("inactive"))
        self.assertAlmostEqual(stats["active_pct"], round(100 * statuses.count("active") / len(statuses), 1))
        self.assertAlmostEqual(stats["active_pct"] + stats["expired_pct"] + stats["never_pct"], 100, delta=0.2)

    def test_expiring_list_for_every_window(self):
        for days in (7, 14, 30):
            report = self.membership(expiring=days)
            expected = expected_expiring_ids(self.conn, TODAY, days)
            self.assertEqual(sorted(r["id"] for r in report["expiring"]), expected, days)
            self.assertEqual(report["stats"]["expiring_count"], len(expected))
            left = [r["days_left"] for r in report["expiring"]]
            self.assertEqual(left, sorted(left))
            self.assertTrue(all(0 <= d <= days for d in left))
        self.assertGreater(len(expected_expiring_ids(self.conn, TODAY, 30)), len(expected_expiring_ids(self.conn, TODAY, 7)) - 1)

    def test_renewed_members_are_not_listed_as_expiring(self):
        listed = {r["member_id"] for r in self.membership(expiring=30)["expiring"]}
        for member_id in listed:
            later = self.scalar("SELECT COUNT(*) FROM subscriptions WHERE member_id = ? AND start_date > ?", (member_id, TODAY.isoformat()))
            self.assertEqual(later, 0)

    def test_expiring_rows_show_balance_and_phone(self):
        row = self.membership(expiring=30)["expiring"][0]
        paid = self.scalar("SELECT COALESCE(SUM(amount), 0) FROM payments WHERE subscription_id = ?", (row["id"],))
        price = self.scalar("SELECT price_at_purchase FROM subscriptions WHERE id = ?", (row["id"],))
        self.assertAlmostEqual(row["balance"], price - paid, places=2)
        self.assertEqual(row["phone"], self.scalar("SELECT phone FROM members WHERE id = ?", (row["member_id"],)))

    def test_lapsed_list_for_every_window(self):
        for days in (30, 60, 90):
            report = self.membership(lapsed=days)
            expected = expected_lapsed_members(self.conn, TODAY, days)
            self.assertEqual(sorted(r["member_id"] for r in report["lapsed"]), expected, days)
            self.assertEqual(report["stats"]["lapsed_count"], len(expected))
            ends = [r["last_end"] for r in report["lapsed"]]
            self.assertEqual(ends, sorted(ends, reverse=True))
            for r in report["lapsed"]:
                self.assertEqual(r["days_since"], (TODAY - to_date(r["last_end"])).days)
        self.assertGreater(len(expected_lapsed_members(self.conn, TODAY, 90)), 0)

    def test_members_with_an_upcoming_subscription_are_not_lapsed(self):
        upcoming_members = {r[0] for r in self.conn.execute("SELECT member_id FROM subscriptions WHERE start_date > ?", (TODAY.isoformat(),))}
        lapsed = {r["member_id"] for r in self.membership(lapsed=90)["lapsed"]}
        self.assertFalse(upcoming_members & lapsed)

    def test_member_with_a_gap_before_the_next_subscription_is_not_lapsed(self):
        """Ended 10 days ago, but the next subscription is already booked: nobody needs to call this member."""
        def add_member(number, booked_next):
            cursor = self.conn.execute(
                "INSERT INTO members (member_code, first_name, last_name, phone, gender, join_date) VALUES (?, 'Gap', ?, ?, 'male', ?)",
                (f"GYM-8{number:03d}", f"Case{number}", f"0100999{number:04d}", (TODAY - timedelta(days=60)).isoformat()))
            member_id = cursor.lastrowid
            plan = (1, 400)
            ended = TODAY - timedelta(days=10)
            self.conn.execute("INSERT INTO subscriptions (member_id, plan_id, start_date, end_date, price_at_purchase) VALUES (?, ?, ?, ?, ?)",
                              (member_id, plan[0], (ended - timedelta(days=29)).isoformat(), ended.isoformat(), plan[1]))
            if booked_next:
                start = TODAY + timedelta(days=5)
                self.conn.execute("INSERT INTO subscriptions (member_id, plan_id, start_date, end_date, price_at_purchase) VALUES (?, ?, ?, ?, ?)",
                                  (member_id, plan[0], start.isoformat(), (start + timedelta(days=29)).isoformat(), plan[1]))
            return member_id

        booked, not_booked = add_member(1, True), add_member(2, False)
        self.conn.commit()
        lapsed = {r["member_id"] for r in self.membership(lapsed=30)["lapsed"]}
        self.assertNotIn(booked, lapsed)
        self.assertIn(not_booked, lapsed)                                  # the control: really lapsed
        self.assertEqual(sorted(lapsed), expected_lapsed_members(self.conn, TODAY, 30))

    def test_renewal_rate(self):
        ended, renewed = expected_renewal(self.conn, TODAY)
        stats = self.membership()["stats"]
        self.assertEqual((stats["renewal_ended"], stats["renewal_renewed"]), (ended, renewed))
        self.assertGreater(ended, 0)
        self.assertEqual(stats["renewal_rate"], round(100 * renewed / ended, 1))

    def test_average_subscriptions_and_new_members(self):
        stats = self.membership()["stats"]
        subs = subscriptions(self.conn)
        self.assertEqual(stats["avg_subscriptions"], round(len(subs) / len({s["member"] for s in subs}), 1))
        month_first = TODAY.replace(day=1).isoformat()
        self.assertEqual(stats["new_this_month"], self.scalar("SELECT COUNT(*) FROM members WHERE join_date >= ?", (month_first,)))

    def test_new_members_chart(self):
        chart = self.membership()["charts"]["new_members"]
        self.assertEqual(len(chart["labels"]), 12)
        counts = defaultdict(int)
        for row in self.conn.execute("SELECT join_date FROM members"):
            counts[row[0][:7]] += 1
        keys = month_keys(month_start(TODAY, 11), TODAY)
        self.assertEqual(chart["values"], [counts.get(k, 0) for k in keys])
        self.assertEqual(chart["labels"][-1], TODAY.strftime("%b %y"))

    def test_plan_and_trainer_charts(self):
        charts = self.membership()["charts"]
        valid = [s for s in subscriptions(self.conn) if s["start"] <= TODAY <= s["end"]]
        plan_names = {r["id"]: r["name"] for r in self.conn.execute("SELECT id, name FROM membership_plans")}
        expected_plans = defaultdict(int)
        for s in valid:
            expected_plans[plan_names[s["plan"]]] += 1
        self.assertEqual(dict(zip(charts["plans"]["labels"], charts["plans"]["values"])), dict(expected_plans))

        statuses = expected_member_status(self.conn, TODAY)
        trainer_names = {r["id"]: f"{r['first_name']} {r['last_name']}" for r in self.conn.execute("SELECT id, first_name, last_name FROM trainers")}
        expected_trainers = defaultdict(int)
        for row in self.conn.execute("SELECT id, trainer_id FROM members"):
            if statuses[row["id"]] == "active":
                expected_trainers[trainer_names.get(row["trainer_id"], "No trainer")] += 1
        self.assertEqual(dict(zip(charts["trainers"]["labels"], charts["trainers"]["values"])), dict(expected_trainers))
        self.assertEqual(sum(charts["trainers"]["values"]), self.membership()["stats"]["active"])

    def test_status_chart_adds_up(self):
        chart = self.membership()["charts"]["status"]
        self.assertEqual(sum(chart["values"]), 40)
        self.assertEqual(len(chart["colors"]), 3)

    def test_membership_numbers_agree_with_the_dashboard(self):
        with self.app.test_request_context():
            dash = dashboard_service.get_dashboard_data(TODAY)
        report = self.membership()
        self.assertEqual(report["stats"]["total_members"], dash["stats"]["total_members"])
        self.assertEqual(report["stats"]["active"], dash["stats"]["active_members"])
        self.assertEqual(report["stats"]["expired"] + report["stats"]["never_subscribed"], dash["stats"]["inactive_members"])
        self.assertEqual(self.membership(expiring=7)["stats"]["expiring_count"], dash["stats"]["expiring_soon"])
        self.assertEqual(report["charts"]["plans"]["values"], dash["charts"]["plans"]["values"])


class TestMembershipReportPage(ReportTestCase):
    def test_both_roles_can_open_and_anonymous_cannot(self):
        self.assertEqual(self.client.get("/reports/").status_code, 302)
        for role in ("admin", "staff"):
            self.client = self.app.test_client()
            self.login(role)
            self.assertEqual(self.client.get("/reports/").status_code, 200, role)

    def test_page_shows_sections_numbers_and_chart_data(self):
        self.login()
        html = self.html("/reports/")
        for text in ("Membership report", "Membership status", "New members per month", "Active subscriptions by plan",
                     "Active members per trainer", "Renewal rate", "How the numbers are calculated", "Print / Save as PDF"):
            self.assertIn(text, html)
        for canvas in ("status", "new_members", "plans", "trainers"):
            self.assertIn(f'data-chart="{canvas}"', html)
        data = self.chart_data("/reports/")
        self.assertEqual(data["charts"], self.membership()["charts"])

    def test_window_selectors(self):
        self.login()
        html = self.html("/reports/?expiring=30&lapsed=90")
        self.assertIn("expiring within 30 days", html)
        self.assertIn("Lapsed during the last 90 days", html)
        self.assertRegex(html, r'<option value="30" selected>30 days</option>')
        for query in ("expiring=5", "expiring=abc", "lapsed=-1", "lapsed=9999", "expiring=&lapsed="):
            html = self.html(f"/reports/?{query}")
            self.assertIn("expiring within 7 days", html, query)
            self.assertIn("Lapsed during the last 30 days", html, query)

    def test_only_admin_sees_the_revenue_tab(self):
        self.login("staff")
        html = self.html("/reports/")
        self.assertNotIn("Revenue report", html)
        self.assertNotIn("/reports/revenue", html)
        self.client = self.app.test_client()
        self.login("admin")
        self.assertIn("Revenue report", self.html("/reports/"))

    def test_member_links_work(self):
        self.login()
        html = self.html("/reports/?expiring=30&lapsed=90")
        links = set(re.findall(r'href="(/members/\d+)"', html))
        self.assertGreaterEqual(len(links), 3)
        for link in list(links)[:5]:
            self.assertEqual(self.client.get(link).status_code, 200)

    def test_sidebar_link_and_quick_search_box(self):
        self.login("staff")
        html = self.html("/reports/")
        self.assertIn("<span>Reports</span>", html)
        self.assertRegex(html, r'<form class="topbar-search[^>]*action="/members/"')
        self.assertIn("GYM-0012", self.html("/members/?q=GYM-0012"))        # what the quick-search box submits

    def test_empty_database_gives_zeros_not_errors(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "empty.db"
            init_db(path)
            with closing(connect(path)) as conn:
                conn.execute("INSERT INTO users (username, password_hash, full_name, role) VALUES ('admin', ?, 'Admin', 'admin')", (hash_password("Admin@123"),))
                conn.commit()
            app = create_app({"TESTING": True, "DATABASE": str(path), "SECRET_KEY": "x"})
            client = app.test_client()
            log_in(client, "admin", "Admin@123")
            for url in ("/reports/", "/reports/revenue", "/reports/revenue?preset=all", "/reports/revenue?preset=this_month",
                        "/reports/membership.csv", "/reports/revenue.csv", "/reports/revenue.csv?kind=monthly"):
                self.assertEqual(client.get(url).status_code, 200, url)
            html = client.get("/reports/revenue").get_data(as_text=True)
            self.assertIn("No payments in this period", html)
            self.assertIn("Every subscription is fully paid", html)

    def test_plan_names_cannot_break_the_page_or_the_chart_data(self):
        evil = "</script><script>alert(1)</script>"
        self.conn.execute("UPDATE membership_plans SET name = ? WHERE id = 1", (evil,))
        self.conn.commit()
        self.login()
        for url in ("/reports/", "/reports/revenue"):
            html = self.html(url)
            self.assertNotIn("<script>alert(1)", html)
            data = json.loads(re.search(r'id="report-data">(.*?)</script>', html, re.S).group(1))     # still valid JSON
            self.assertIn(evil, json.dumps(data))


# ===========================================================================
class TestPeriods(ReportTestCase):
    def test_presets_for_awkward_dates(self):
        """Month ends, January (previous year), leap day and year ends."""
        first_payment = date(2025, 11, 3)
        for today in (date(2026, 11, 30), date(2026, 1, 31), date(2026, 3, 31), date(2028, 3, 1), date(2028, 2, 29),
                      date(2026, 12, 31), date(2027, 1, 1), date(2026, 5, 15)):
            for preset in ("this_month", "last_month", "last_3_months", "last_12_months", "this_year", "all"):
                got = report_service.resolve_preset(preset, today, first_payment)
                self.assertEqual(got, expected_preset(preset, today, first_payment), (today, preset))

    def test_parse_period_default_and_presets(self):
        self.login()
        for preset in report_service.PRESETS:
            first = to_date(self.scalar("SELECT MIN(payment_date) FROM payments"))
            start, end, chosen, error = self.call(report_service.parse_period, {"preset": preset}, TODAY)
            self.assertEqual((start, end, chosen, error), (*expected_preset(preset, TODAY, first), preset, None), preset)
        self.assertEqual(self.call(report_service.parse_period, {}, TODAY)[2:], ("last_12_months", None))

    def test_custom_dates(self):
        start, end, preset, error = self.call(report_service.parse_period, {"date_from": "2026-03-01", "date_to": "2026-03-31"}, TODAY)
        self.assertEqual((start, end, preset, error), (date(2026, 3, 1), date(2026, 3, 31), None, None))

    def test_invalid_periods_fall_back_with_a_message(self):
        future = (TODAY + timedelta(days=1)).isoformat()
        cases = [({"date_from": "2026-05-01", "date_to": "2026-04-01"}, "before"), ({"date_from": "abc", "date_to": "2026-04-01"}, "YYYY-MM-DD"),
                 ({"date_from": "2026-02-30", "date_to": "2026-04-01"}, "YYYY-MM-DD"), ({"date_from": "2026-01-01"}, "both dates"),
                 ({"date_from": "2026-01-01", "date_to": future}, "future"), ({"date_from": "2000-01-01", "date_to": "2026-01-01"}, "too long")]
        default = expected_preset("last_12_months", TODAY)
        for args, message in cases:
            start, end, preset, error = self.call(report_service.parse_period, args, TODAY)
            self.assertIn(message, error or "", args)
            self.assertEqual((start, end, preset), (*default, "last_12_months"), args)

    def test_preset_wins_over_dates_and_unknown_preset_is_ignored(self):
        start, end, preset, _ = self.call(report_service.parse_period, {"preset": "this_month", "date_from": "2020-01-01", "date_to": "2020-02-01"}, TODAY)
        self.assertEqual((start, preset), (TODAY.replace(day=1), "this_month"))
        self.assertEqual(self.call(report_service.parse_period, {"preset": "forever"}, TODAY)[2], "last_12_months")

    def test_month_keys(self):
        self.assertEqual(month_keys(date(2026, 11, 20), date(2027, 2, 3)), ["2026-11", "2026-12", "2027-01", "2027-02"])
        self.assertEqual(month_keys(date(2026, 5, 31), date(2026, 5, 1)), ["2026-05"])


class TestRevenueReportNumbers(ReportTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def check_period(self, start, end):
        payments = payments_in(self.conn, start, end)
        report = self.revenue(start, end)
        stats = report["stats"]
        total = round(sum(p["amount"] for p in payments), 2)
        self.assertEqual(stats["total"], total, (start, end))
        self.assertEqual(stats["count"], len(payments))
        if payments:
            self.assertEqual(stats["average"], round(total / len(payments), 2))
            self.assertEqual(stats["largest"], max(p["amount"] for p in payments))
        else:
            self.assertIsNone(stats["average"])
        # monthly summary: every month present, zero-filled, adds up to the total
        by_month = defaultdict(float)
        for p in payments:
            by_month[p["date"].strftime("%Y-%m")] += p["amount"]
        self.assertEqual([m["key"] for m in report["monthly"]], month_keys(start, end))
        for m in report["monthly"]:
            self.assertAlmostEqual(m["revenue"], by_month.get(m["key"], 0), places=2)
        self.assertAlmostEqual(sum(m["revenue"] for m in report["monthly"]), total, places=2)
        self.assertEqual(sum(m["payments"] for m in report["monthly"]), len(payments))
        # by method / by plan
        for key, rows, field in (("method", report["by_method"], "method"), ("plan", report["by_plan"], "plan")):
            expected = defaultdict(float)
            for p in payments:
                expected[p[field]] += p["amount"]
            self.assertEqual({r["name"]: r["total"] for r in rows}, {k: round(v, 2) for k, v in expected.items()}, key)
            if payments:
                self.assertAlmostEqual(sum(r["share"] for r in rows), 100, delta=0.3)
        self.assertEqual(report["charts"]["monthly"]["values"], [m["revenue"] for m in report["monthly"]])
        return report

    def test_many_periods_match_independent_calculation(self):
        periods = [expected_preset(p, TODAY, date.fromisoformat(self.scalar("SELECT MIN(payment_date) FROM payments")))
                   for p in ("this_month", "last_month", "last_3_months", "last_12_months", "this_year", "all")]
        periods += [(TODAY, TODAY), (TODAY - timedelta(days=45), TODAY - timedelta(days=15)), (date(2000, 1, 1), date(2000, 12, 31))]
        for start, end in periods:
            with self.subTest(start=start, end=end):
                self.check_period(start, end)

    def test_all_time_total_equals_everything_ever_paid(self):
        first = to_date(self.scalar("SELECT MIN(payment_date) FROM payments"))
        report = self.check_period(first, TODAY)
        self.assertEqual(report["stats"]["total"], self.summary["revenue"])
        self.assertEqual(report["stats"]["count"], self.scalar("SELECT COUNT(*) FROM payments"))

    def test_boundary_days_are_included(self):
        day = to_date(self.scalar("SELECT payment_date FROM payments ORDER BY payment_date LIMIT 1 OFFSET 10"))
        one_day = self.revenue(day, day)["stats"]
        expected = [p for p in payments_in(self.conn, day, day)]
        self.assertGreater(len(expected), 0)
        self.assertEqual(one_day["count"], len(expected))
        before = self.revenue(day, day)["stats"]["count"] + self.revenue(day - timedelta(days=1), day - timedelta(days=1))["stats"]["count"]
        self.assertEqual(self.revenue(day - timedelta(days=1), day)["stats"]["count"], before)

    def test_comparison_with_previous_period(self):
        start, end = TODAY - timedelta(days=29), TODAY                    # 30 days
        stats = self.revenue(start, end)["stats"]
        prev_start, prev_end = start - timedelta(days=30), start - timedelta(days=1)
        self.assertEqual((stats["previous_from"], stats["previous_to"]), (prev_start, prev_end))
        previous = round(sum(p["amount"] for p in payments_in(self.conn, prev_start, prev_end)), 2)
        self.assertEqual(stats["previous_total"], previous)
        self.assertGreater(previous, 0)
        self.assertEqual(stats["change"], round(100 * (stats["total"] - previous) / previous, 1))

    def test_percentage_is_hidden_when_the_previous_period_is_not_fully_recorded(self):
        """The sample data starts about 13 months ago, so a 12-month comparison would be misleading."""
        first = to_date(self.scalar("SELECT MIN(payment_date) FROM payments"))
        start = month_start(TODAY, 11)                                    # "last 12 months": previous period starts 24 months back
        stats = self.revenue(start, TODAY)["stats"]
        self.assertGreater(stats["previous_total"], 0)                    # there IS some older revenue...
        self.assertFalse(stats["comparable"])                             # ...but not the whole previous period
        self.assertIsNone(stats["change"])
        self.assertEqual(stats["first_payment"], first)
        self.login()
        html = self.html("/reports/revenue")
        self.assertIn("Not comparable: payment records start on", html)
        self.assertNotIn("+693", html)
        # a window whose previous period lies fully inside the recorded history IS compared
        short = self.revenue(TODAY - timedelta(days=29), TODAY)["stats"]
        self.assertTrue(short["comparable"])
        self.assertIsNotNone(short["change"])

    def test_no_previous_revenue_gives_no_percentage(self):
        self.assertIsNone(self.revenue(date(2000, 1, 1), date(2000, 12, 31))["stats"]["change"])
        first = to_date(self.scalar("SELECT MIN(payment_date) FROM payments"))
        self.assertIsNone(self.revenue(first - timedelta(days=5), first + timedelta(days=5))["stats"]["change"])

    def test_month_to_month_change(self):
        monthly = self.revenue(month_start(TODAY, 11), TODAY)["monthly"]
        for before, after in zip(monthly, monthly[1:]):
            if before["revenue"] > 0:
                self.assertEqual(after["change"], round(100 * (after["revenue"] - before["revenue"]) / before["revenue"], 1))
            else:
                self.assertIsNone(after["change"])
        self.assertIsNone(monthly[0]["change"])

    def test_best_month_and_empty_months(self):
        report = self.revenue(date(2000, 1, 1), date(2000, 3, 31))
        self.assertIsNone(report["stats"]["best_month"])
        self.assertEqual([m["revenue"] for m in report["monthly"]], [0, 0, 0])
        full = self.revenue(month_start(TODAY, 11), TODAY)
        top = max(full["monthly"], key=lambda m: m["revenue"])
        self.assertEqual(full["stats"]["best_month"]["key"], top["key"])

    def test_outstanding_balances_match_independent_calculation(self):
        owed = {}
        for s in subscriptions(self.conn):
            paid = sum(r[0] for r in self.conn.execute("SELECT amount FROM payments WHERE subscription_id = ?", (s["id"],)))
            if round(s["price"] - paid, 2) > 0:
                owed[s["id"]] = round(s["price"] - paid, 2)
        self.assertGreater(len(owed), 0)
        stats = self.revenue(TODAY, TODAY)["stats"]
        self.assertEqual(stats["outstanding_count"], len(owed))
        self.assertAlmostEqual(stats["outstanding_total"], sum(owed.values()), places=2)
        top = self.revenue(TODAY, TODAY)["outstanding"]
        self.assertEqual([r["balance"] for r in top], sorted(owed.values(), reverse=True)[:10])

    def test_agrees_with_the_dashboard(self):
        with self.app.test_request_context():
            dash = dashboard_service.get_dashboard_data(TODAY)
        report = self.revenue(month_start(TODAY, 11), TODAY)
        self.assertEqual(report["charts"]["monthly"]["values"], dash["charts"]["revenue"]["values"])
        self.assertEqual(report["charts"]["monthly"]["labels"], dash["charts"]["revenue"]["labels"])
        first = to_date(self.scalar("SELECT MIN(payment_date) FROM payments"))
        self.assertEqual(self.revenue(first, TODAY)["stats"]["total"], dash["stats"]["total_revenue"])
        self.assertEqual(self.revenue(TODAY.replace(day=1), TODAY)["stats"]["total"], dash["stats"]["month_revenue"])


class TestRevenueReportPage(ReportTestCase):
    def test_only_admin_can_open_it(self):
        self.assertEqual(self.client.get("/reports/revenue").status_code, 302)
        self.login("staff")
        for url in ("/reports/revenue", "/reports/revenue?preset=all", "/reports/revenue.csv", "/reports/revenue.csv?kind=monthly"):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.client = self.app.test_client()
        self.login("admin")
        self.assertEqual(self.client.get("/reports/revenue").status_code, 200)

    def test_default_page_content(self):
        self.login()
        html = self.html("/reports/revenue")
        start, end = expected_preset("last_12_months", TODAY)
        for text in ("Revenue report", "Monthly revenue", "Revenue by payment method", "Revenue by plan", "Monthly summary",
                     "Largest outstanding balances", f'value="{start.isoformat()}"', f'value="{end.isoformat()}"', "Print / Save as PDF"):
            self.assertIn(text, html)
        total = round(sum(p["amount"] for p in payments_in(self.conn, start, end)))
        self.assertIn(f"{total:,}", html)
        self.assertRegex(html, r'status-chip active"[^>]*aria-current="true">Last 12 months')

    def test_quick_period_buttons(self):
        self.login()
        first = date.fromisoformat(self.scalar("SELECT MIN(payment_date) FROM payments"))
        for preset, label in report_service.PRESET_LABELS.items():
            html = self.html(f"/reports/revenue?preset={preset}")
            start, end = expected_preset(preset, TODAY, first)
            self.assertIn(f'value="{start.isoformat()}"', html, preset)
            self.assertIn(f'value="{end.isoformat()}"', html, preset)
            self.assertRegex(html, rf'status-chip active"[^>]*aria-current="true">{label}', preset)

    def test_custom_period_form(self):
        self.login()
        html = self.html("/reports/revenue?date_from=2026-03-01&date_to=2026-03-31")
        self.assertIn('value="2026-03-01"', html)
        self.assertNotIn("aria-current", html.split("Quick periods")[1].split("</div>")[0])     # no quick button highlighted
        total = round(sum(p["amount"] for p in payments_in(self.conn, date(2026, 3, 1), date(2026, 3, 31))))
        self.assertIn(f"{total:,}", html)

    def test_invalid_period_shows_message_and_default_report(self):
        self.login()
        response = self.client.get("/reports/revenue?date_from=2026-05-01&date_to=2026-04-01")
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("must be before", html)
        self.assertIn("Showing the last 12 months instead", html)
        for query in ("date_from=abc", "date_to=2026-01-01", "date_from=%27%3B+DROP+TABLE+payments%3B--&date_to=x", "preset=%00"):
            self.assertEqual(self.client.get(f"/reports/revenue?{query}").status_code, 200, query)
        self.assertGreater(self.scalar("SELECT COUNT(*) FROM payments"), 0)

    def test_chart_data_on_the_page_matches_the_service(self):
        self.login()
        start, end = expected_preset("this_year", TODAY)
        data = self.chart_data("/reports/revenue?preset=this_year")
        self.assertEqual(data["charts"], self.revenue(start, end)["charts"])
        self.assertEqual(data["currency"], "EGP")

    def test_table_totals_row(self):
        self.login()
        html = self.html("/reports/revenue?preset=last_12_months")
        start, end = expected_preset("last_12_months", TODAY)
        payments = payments_in(self.conn, start, end)
        footer = html.split("<tfoot>")[1].split("</tfoot>")[0]
        self.assertIn(f"{len(payments)}", footer)
        self.assertIn(f"{int(round(sum(p['amount'] for p in payments))):,}", footer)
        self.assertEqual(html.count("<tr>") >= 12, True)


class TestCsvExports(ReportTestCase):
    def test_membership_csv(self):
        self.login()
        response = self.client.get("/reports/membership.csv")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response.headers["Content-Type"])
        self.assertIn(f'attachment; filename="members_all_{TODAY.isoformat()}.csv"', response.headers["Content-Disposition"])
        rows = parse_csv(response)
        self.assertEqual(rows[0], report_service.MEMBERSHIP_CSV_HEADER)
        self.assertEqual(len(rows) - 1, 40)
        statuses = expected_member_status(self.conn, TODAY)
        for row in rows[1:]:
            member_id = self.scalar("SELECT id FROM members WHERE member_code = ?", (row[0],))
            self.assertEqual(row[7], statuses[member_id], row[0])
            self.assertEqual(row[3], self.scalar("SELECT phone FROM members WHERE id = ?", (member_id,)))
        self.assertEqual([r[0] for r in rows[1:]], sorted(r[0] for r in rows[1:]))

    def test_membership_csv_status_filter(self):
        self.login()
        statuses = expected_member_status(self.conn, TODAY)
        for status in ("active", "expired", "inactive"):
            rows = parse_csv(self.client.get(f"/reports/membership.csv?status={status}"))
            self.assertEqual(len(rows) - 1, list(statuses.values()).count(status), status)
            self.assertTrue(all(r[7] == status for r in rows[1:]))
        self.assertEqual(self.client.get("/reports/membership.csv?status=nonsense").status_code, 400)

    def test_staff_can_export_members_but_anonymous_cannot(self):
        self.assertEqual(self.client.get("/reports/membership.csv").status_code, 302)
        self.login("staff")
        self.assertEqual(self.client.get("/reports/membership.csv").status_code, 200)

    def test_revenue_payments_csv(self):
        self.login()
        start, end = TODAY - timedelta(days=60), TODAY
        response = self.client.get(f"/reports/revenue.csv?kind=payments&date_from={start}&date_to={end}")
        self.assertEqual(response.status_code, 200)
        self.assertIn(f"revenue_payments_{start}_to_{end}.csv", response.headers["Content-Disposition"])
        rows = parse_csv(response)
        self.assertEqual(rows[0], report_service.REVENUE_PAYMENTS_HEADER)
        expected = payments_in(self.conn, start, end)
        self.assertEqual(len(rows) - 1, len(expected))
        self.assertAlmostEqual(sum(float(r[8]) for r in rows[1:]), sum(p["amount"] for p in expected), places=2)
        dates = [r[0] for r in rows[1:]]
        self.assertEqual(dates, sorted(dates))
        self.assertTrue(all(start.isoformat() <= d <= end.isoformat() for d in dates))

    def test_revenue_monthly_csv_matches_the_report(self):
        self.login()
        start, end = month_start(TODAY, 5), TODAY
        rows = parse_csv(self.client.get(f"/reports/revenue.csv?kind=monthly&date_from={start}&date_to={end}"))
        report = self.revenue(start, end)
        self.assertEqual(rows[0], report_service.REVENUE_MONTHLY_HEADER)
        self.assertEqual([r[0] for r in rows[1:]], [m["key"] for m in report["monthly"]])
        self.assertEqual([float(r[2]) for r in rows[1:]], [m["revenue"] for m in report["monthly"]])
        self.assertAlmostEqual(sum(float(r[2]) for r in rows[1:]), report["stats"]["total"], places=2)

    def test_revenue_csv_uses_preset_and_rejects_bad_requests(self):
        self.login()
        rows = parse_csv(self.client.get("/reports/revenue.csv?preset=all"))
        self.assertEqual(len(rows) - 1, self.scalar("SELECT COUNT(*) FROM payments"))
        self.assertEqual(self.client.get("/reports/revenue.csv?kind=secrets").status_code, 400)
        self.assertEqual(self.client.get("/reports/revenue.csv?date_from=2026-05-01&date_to=2026-04-01").status_code, 400)

    def test_download_buttons_carry_the_selected_period(self):
        self.login()
        html = self.html("/reports/revenue?date_from=2026-03-01&date_to=2026-03-31")
        self.assertIn("kind=monthly&amp;date_from=2026-03-01&amp;date_to=2026-03-31", html)
        self.assertIn("kind=payments&amp;date_from=2026-03-01&amp;date_to=2026-03-31", html)

    def test_formula_injection_is_neutralised(self):
        self.conn.execute("UPDATE members SET first_name = '=HYPERLINK(\"http://evil.example\",\"x\")', email = '@SUM(1+1)@x.com', phone = '+cmd|calc' WHERE id = 1")
        self.conn.execute("UPDATE members SET phone = '+201012345678' WHERE id = 2")
        self.conn.commit()
        self.login()
        rows = {r[0]: r for r in parse_csv(self.client.get("/reports/membership.csv"))[1:]}
        first = rows["GYM-0001"]
        self.assertTrue(first[1].startswith("'="))
        self.assertTrue(first[4].startswith("'@"))
        self.assertTrue(first[3].startswith("'+cmd"))
        self.assertEqual(rows["GYM-0002"][3], "+201012345678")                  # a real phone number is left alone

    def test_safe_cell_rules(self):
        for text in ("=1+1", "@SUM(A1)", "+cmd|x", "-cmd|x", "\tx", "\rx"):
            self.assertTrue(safe_cell(text).startswith("'"), repr(text))
        for value in ("+201012345678", "-5", "-5.5", "plain", "Ahmed", "", None, 12, 12.5, "0100"):
            self.assertEqual(safe_cell(value), value, repr(value))

    def test_arabic_text_survives_the_export(self):
        self.conn.execute("UPDATE members SET first_name = 'محمد', last_name = 'علي' WHERE id = 3")
        self.conn.commit()
        self.login()
        rows = {r[0]: r for r in parse_csv(self.client.get("/reports/membership.csv"))[1:]}
        self.assertEqual((rows["GYM-0003"][1], rows["GYM-0003"][2]), ("محمد", "علي"))


if __name__ == "__main__":
    unittest.main()
