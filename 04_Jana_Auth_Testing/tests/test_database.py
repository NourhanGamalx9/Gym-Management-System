"""Phase 2 tests: schema rules, relationships and sample-data quality.

Run from the project root:
    python -m unittest discover -s tests -v
"""
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from werkzeug.security import check_password_hash  # noqa: E402

from app.db import connect  # noqa: E402
from app.models import Member, Subscription, User  # noqa: E402
from app.utils.dates import parse_date, subscription_end_date, subscription_status  # noqa: E402
from scripts.seed_database import seed_database  # noqa: E402

# A fixed date proves the data is built relative to "today", not to the real clock.
TODAY = date(2026, 11, 28)


class DatabaseTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmp.name) / "test_gym.db"
        cls.summary = seed_database(cls.db_path, today=TODAY, reset=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.conn = connect(self.db_path)

    def tearDown(self):
        self.conn.rollback()  # undo any change a test made
        self.conn.close()

    def scalar(self, sql, params=()):
        return self.conn.execute(sql, params).fetchone()[0]


class TestSampleData(DatabaseTestCase):
    def test_row_counts_are_sufficient(self):
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM users"), 3)
        self.assertGreaterEqual(self.scalar("SELECT COUNT(*) FROM trainers"), 5)
        self.assertGreaterEqual(self.scalar("SELECT COUNT(*) FROM membership_plans"), 5)
        self.assertGreaterEqual(self.scalar("SELECT COUNT(*) FROM members"), 30)
        self.assertGreaterEqual(self.scalar("SELECT COUNT(*) FROM subscriptions"), 50)
        self.assertGreaterEqual(self.scalar("SELECT COUNT(*) FROM payments"), 60)

    def test_both_roles_have_test_accounts(self):
        roles = {r["role"] for r in self.conn.execute("SELECT role FROM users")}
        self.assertEqual(roles, {"admin", "staff"})

    def test_passwords_are_hashed_not_plain(self):
        for row in self.conn.execute("SELECT username, password_hash FROM users"):
            self.assertNotIn("Admin@123", row["password_hash"])
            self.assertNotIn("Staff@123", row["password_hash"])
        admin = User.from_row(self.conn.execute("SELECT * FROM users WHERE username='admin'").fetchone())
        self.assertTrue(admin.check_password("Admin@123"))
        self.assertFalse(admin.check_password("wrong"))
        self.assertTrue(admin.is_admin)
        staff = self.conn.execute("SELECT password_hash FROM users WHERE username='staff'").fetchone()
        self.assertTrue(check_password_hash(staff["password_hash"], "Staff@123"))

    def test_membership_status_mix_supports_reports(self):
        """Dashboard and reports need active, expiring, expired and never-subscribed members."""
        latest = {}  # member_id -> list of statuses
        for row in self.conn.execute("SELECT member_id, start_date, end_date FROM subscriptions"):
            latest.setdefault(row["member_id"], []).append(
                subscription_status(row["start_date"], row["end_date"], TODAY))
        all_ids = [r["id"] for r in self.conn.execute("SELECT id FROM members")]
        active = [m for m in all_ids if {"active", "expiring_soon"} & set(latest.get(m, []))]
        expired = [m for m in all_ids if m in latest and m not in active]
        never = [m for m in all_ids if m not in latest]
        expiring = [m for m in all_ids if "expiring_soon" in latest.get(m, [])]
        self.assertGreaterEqual(len(active), 15)
        self.assertGreaterEqual(len(expired), 5)
        self.assertGreaterEqual(len(never), 3)
        self.assertGreaterEqual(len(expiring), 4)

    def test_there_are_recent_registrations(self):
        cutoff = (TODAY - timedelta(days=10)).isoformat()
        self.assertGreaterEqual(self.scalar("SELECT COUNT(*) FROM members WHERE join_date >= ?", (cutoff,)), 4)

    def test_subscriptions_of_one_member_do_not_overlap(self):
        rows = self.conn.execute(
            "SELECT member_id, start_date, end_date FROM subscriptions ORDER BY member_id, start_date").fetchall()
        for previous, current in zip(rows, rows[1:]):
            if previous["member_id"] == current["member_id"]:
                self.assertLess(previous["end_date"], current["start_date"])

    def test_subscription_length_matches_plan(self):
        sql = ("SELECT s.start_date, s.end_date, p.duration_days FROM subscriptions s "
               "JOIN membership_plans p ON p.id = s.plan_id")
        for row in self.conn.execute(sql):
            self.assertEqual(subscription_end_date(row["start_date"], row["duration_days"]).isoformat(),
                             row["end_date"])

    def test_payments_are_consistent(self):
        sql = ("SELECT s.id, s.start_date, s.end_date, s.price_at_purchase, "
               "COALESCE(SUM(p.amount), 0) AS paid, MIN(p.payment_date) AS first_pay, MAX(p.payment_date) AS last_pay "
               "FROM subscriptions s LEFT JOIN payments p ON p.subscription_id = s.id GROUP BY s.id")
        partial = 0
        for row in self.conn.execute(sql):
            self.assertGreater(row["paid"], 0, "every subscription has at least one payment")
            self.assertLessEqual(row["paid"], row["price_at_purchase"])
            self.assertLessEqual(row["last_pay"], TODAY.isoformat())
            if subscription_status(row["start_date"], row["end_date"], TODAY) != "upcoming":
                self.assertGreaterEqual(row["first_pay"], row["start_date"])
            if row["paid"] < row["price_at_purchase"]:
                partial += 1
        self.assertGreaterEqual(partial, 1, "sample data should include a balance still to pay")

    def test_revenue_covers_many_months(self):
        months = self.scalar("SELECT COUNT(DISTINCT substr(payment_date, 1, 7)) FROM payments")
        self.assertGreaterEqual(months, 10)

    def test_all_payment_methods_and_plans_used(self):
        self.assertEqual(self.scalar("SELECT COUNT(DISTINCT method) FROM payments"), 4)
        self.assertGreaterEqual(self.scalar("SELECT COUNT(DISTINCT plan_id) FROM subscriptions"), 5)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM membership_plans WHERE is_active = 0"), 1)
        self.assertGreaterEqual(self.scalar("SELECT COUNT(*) FROM trainers WHERE is_active = 0"), 1)

    def test_seed_refuses_to_overwrite_without_reset(self):
        with self.assertRaises(FileExistsError):
            seed_database(self.db_path, today=TODAY, reset=False)


class TestSampleDataOnAnyDate(unittest.TestCase):
    """The sample data is built relative to the day it is created. The scenarios that demos, filters and
    reports need must exist on ANY day (this was missing on about half of all dates before it was tested)."""

    def test_guaranteed_scenarios_on_many_different_dates(self):
        import tempfile
        starts = [date(2026, 12, 8), date(2026, 12, 25), date(2027, 1, 31), date(2027, 2, 28), date(2028, 2, 29), date(2027, 4, 15),
                  date(2027, 7, 1), date(2027, 8, 20), date(2027, 10, 10), date(2027, 12, 31), date(2029, 3, 3), date(2030, 6, 6)]
        for today in starts:
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "t.db"
                summary = seed_database(path, today=today, reset=True)
                with closing(connect(path)) as conn:
                    partial = conn.execute("SELECT COUNT(*) FROM (SELECT s.id FROM subscriptions s JOIN payments p ON p.subscription_id = s.id "
                                           "GROUP BY s.id HAVING SUM(p.amount) < s.price_at_purchase - 0.005)").fetchone()[0]
                    recent = conn.execute("SELECT COUNT(*) FROM members WHERE join_date >= ?", ((today - timedelta(days=10)).isoformat(),)).fetchone()[0]
                    never = conn.execute("SELECT COUNT(*) FROM members WHERE id NOT IN (SELECT member_id FROM subscriptions)").fetchone()[0]
                    overpaid = conn.execute("SELECT COUNT(*) FROM (SELECT s.id FROM subscriptions s JOIN payments p ON p.subscription_id = s.id "
                                            "GROUP BY s.id HAVING SUM(p.amount) > s.price_at_purchase + 0.005)").fetchone()[0]
                status = summary["subscription_status"]
                self.assertGreaterEqual(partial, 3, f"{today}: partly paid subscriptions")
                self.assertEqual(overpaid, 0, today)
                self.assertGreaterEqual(status.get("upcoming", 0), 1, today)
                self.assertGreaterEqual(status.get("expiring_soon", 0), 4, today)
                self.assertGreaterEqual(status.get("active", 0), 10, today)
                self.assertGreaterEqual(status.get("expired", 0), 30, today)
                self.assertGreaterEqual(recent, 4, f"{today}: recent registrations")
                self.assertGreaterEqual(never, 3, today)
                self.assertEqual(summary["members"], 40)


class TestConstraints(DatabaseTestCase):
    """The database itself must reject invalid data."""

    def test_foreign_keys_are_on(self):
        self.assertEqual(self.scalar("PRAGMA foreign_keys"), 1)

    def test_subscription_needs_real_member_and_plan(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO subscriptions (member_id, plan_id, start_date, end_date, price_at_purchase)"
                              " VALUES (9999, 1, '2026-01-01', '2026-01-30', 400)")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO subscriptions (member_id, plan_id, start_date, end_date, price_at_purchase)"
                              " VALUES (1, 9999, '2026-01-01', '2026-01-30', 400)")

    def test_payment_needs_real_subscription(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO payments (subscription_id, amount, payment_date, method)"
                              " VALUES (9999, 100, '2026-01-01', 'cash')")

    def test_invalid_values_rejected(self):
        bad_statements = [
            "INSERT INTO users (username, password_hash, full_name, role) VALUES ('x', 'h', 'X', 'guest')",
            "INSERT INTO payments (subscription_id, amount, payment_date, method) VALUES (1, -5, '2026-01-01', 'cash')",
            "INSERT INTO payments (subscription_id, amount, payment_date, method) VALUES (1, 0, '2026-01-01', 'cash')",
            "INSERT INTO payments (subscription_id, amount, payment_date, method) VALUES (1, 5, '2026-01-01', 'bitcoin')",
            "INSERT INTO payments (subscription_id, amount, payment_date, method) VALUES (1, 5, '2026-02-30', 'cash')",
            "INSERT INTO membership_plans (name, duration_days, price) VALUES ('Free', 30, 0)",
            "INSERT INTO membership_plans (name, duration_days, price) VALUES ('Zero', 0, 100)",
            "INSERT INTO subscriptions (member_id, plan_id, start_date, end_date, price_at_purchase)"
            " VALUES (1, 1, '2026-05-10', '2026-05-01', 400)",
            "INSERT INTO members (member_code, first_name, last_name, phone, gender, join_date)"
            " VALUES ('GYM-9001', 'A', 'B', '01000000000', 'male', '2026-13-01')",
            "INSERT INTO members (member_code, first_name, last_name, phone, gender, join_date)"
            " VALUES ('GYM-9002', '  ', 'B', '01000000001', 'male', '2026-01-01')",
            "INSERT INTO members (member_code, first_name, last_name, phone, gender, join_date)"
            " VALUES ('GYM-9003', 'A', 'B', '01000000002', 'other', '2026-01-01')",
        ]
        for sql in bad_statements:
            with self.subTest(sql=sql[:70]):
                with self.assertRaises(sqlite3.IntegrityError):
                    self.conn.execute(sql)

    def test_duplicates_rejected(self):
        member = self.conn.execute("SELECT member_code, phone FROM members WHERE id = 1").fetchone()
        with self.assertRaises(sqlite3.IntegrityError):  # same member code
            self.conn.execute("INSERT INTO members (member_code, first_name, last_name, phone, gender, join_date)"
                              " VALUES (?, 'A', 'B', '01099999999', 'male', '2026-01-01')", (member["member_code"],))
        with self.assertRaises(sqlite3.IntegrityError):  # same phone number
            self.conn.execute("INSERT INTO members (member_code, first_name, last_name, phone, gender, join_date)"
                              " VALUES ('GYM-9999', 'A', 'B', ?, 'male', '2026-01-01')", (member["phone"],))
        with self.assertRaises(sqlite3.IntegrityError):  # usernames ignore upper/lower case
            self.conn.execute("INSERT INTO users (username, password_hash, full_name, role)"
                              " VALUES ('ADMIN', 'h', 'Another Admin', 'staff')")

    def test_member_with_subscriptions_cannot_be_deleted(self):
        member_id = self.scalar("SELECT member_id FROM subscriptions LIMIT 1")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("DELETE FROM members WHERE id = ?", (member_id,))

    def test_member_without_subscriptions_can_be_deleted(self):
        member_id = self.scalar("SELECT id FROM members WHERE id NOT IN (SELECT member_id FROM subscriptions) LIMIT 1")
        self.assertEqual(self.conn.execute("DELETE FROM members WHERE id = ?", (member_id,)).rowcount, 1)

    def test_plan_in_use_cannot_be_deleted(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("DELETE FROM membership_plans WHERE id = 1")

    def test_subscription_with_payments_cannot_be_deleted(self):
        sub_id = self.scalar("SELECT subscription_id FROM payments LIMIT 1")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("DELETE FROM subscriptions WHERE id = ?", (sub_id,))

    def test_deleting_trainer_unassigns_members(self):
        trainer_id = self.scalar("SELECT trainer_id FROM members WHERE trainer_id IS NOT NULL LIMIT 1")
        count = self.scalar("SELECT COUNT(*) FROM members WHERE trainer_id = ?", (trainer_id,))
        self.assertGreater(count, 0)
        self.conn.execute("DELETE FROM trainers WHERE id = ?", (trainer_id,))
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM members WHERE trainer_id = ?", (trainer_id,)), 0)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM members"), 40)  # nobody was deleted


class TestHelpersAndModels(DatabaseTestCase):
    def test_subscription_status_rules(self):
        t = date(2026, 6, 15)
        self.assertEqual(subscription_status("2026-06-20", "2026-07-19", t), "upcoming")
        self.assertEqual(subscription_status("2026-05-01", "2026-05-30", t), "expired")
        self.assertEqual(subscription_status("2026-06-01", "2026-06-22", t), "expiring_soon")  # 7 days left
        self.assertEqual(subscription_status("2026-06-01", "2026-06-23", t), "active")          # 8 days left
        self.assertEqual(subscription_status("2026-06-01", "2026-06-15", t), "expiring_soon")  # last day
        self.assertEqual(subscription_status("2026-06-01", "2026-06-14", t), "expired")        # yesterday

    def test_end_date_is_inclusive(self):
        self.assertEqual(subscription_end_date("2026-01-01", 30), date(2026, 1, 30))

    def test_parse_date(self):
        self.assertEqual(parse_date("2026-02-28"), date(2026, 2, 28))
        for bad in ("2026-02-30", "28/02/2026", "", None, "abc"):
            self.assertIsNone(parse_date(bad))

    def test_models_load_from_rows(self):
        member = Member.from_row(self.conn.execute("SELECT * FROM members WHERE id = 1").fetchone())
        self.assertEqual(member.member_code, "GYM-0001")
        self.assertTrue(member.full_name)
        sub = Subscription.from_row(self.conn.execute("SELECT * FROM subscriptions WHERE id = 1").fetchone())
        self.assertEqual(sub.status(TODAY), "expired")
        self.assertIsNone(Member.from_row(None))


if __name__ == "__main__":
    unittest.main()
