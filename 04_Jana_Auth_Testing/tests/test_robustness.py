"""Phase 8: robustness. Hostile and strange input must never crash the application (no HTTP 500)
and must never damage the database."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.helpers import TODAY, WebTestCase  # noqa: E402

NASTY = [
    "", " ", "   \t  ", "0", "-1", "-0", "1.5", "1e308", "1e999", "nan", "NaN", "inf", "-inf", "007", "+5",
    "9" * 30, "9" * 5000, str(2 ** 63), str(2 ** 63 - 1), str(-2 ** 63),
    "²", "³", "①", "٣٠", "۴۵۶", "１２３", "½",                              # "digits" that are not 0-9
    "x" * 20000, "'", "\"", "'; DROP TABLE members; --", "' OR '1'='1", "%", "_", "\\", "%_\\",
    "<script>alert(1)</script>", "</script><script>alert(1)</script>", "{{7*7}}", "${7*7}", "{%", "<!--", "&lt;",
    "\x00", "a\x00b", "\r\n", "\u202e", "\u200b", "𝕏", "😀", "ﷺ", "Ünïcödé", "../../etc/passwd", "http://evil.example",
    "//evil.example", "javascript:alert(1)", "2026-02-30", "0000-00-00", "9999-12-31", "2026-13-01", "1900-01-01", "2026-1-1",
    "true", "false", "null", "None", "[]", "{}", "undefined",
]

FIELDS = ["first_name", "last_name", "phone", "email", "gender", "date_of_birth", "join_date", "trainer_id", "notes",
          "specialization", "hire_date", "is_active", "name", "duration_days", "price", "member_id", "plan_id", "start_date",
          "pay_now", "amount", "method", "subscription_id", "payment_date", "next", "username", "full_name", "role",
          "password", "password_confirm", "current_password", "new_password", "new_password_confirm"]

QUERY_NAMES = ["q", "status", "plan", "payment", "trainer", "page", "method", "date_from", "date_to", "expiring", "lapsed",
               "preset", "kind", "member_id", "subscription_id", "role"]

# Quick run by default (a few seconds per test). Everything:  GYM_FULL_FUZZ=1 python -m unittest tests.test_robustness
FULL = bool(os.environ.get("GYM_FULL_FUZZ"))
QUICK_VALUES = NASTY if FULL else NASTY[::6]
FIELD_STEP = 3 if FULL else 9

GOOD = {"first_name": "Nour", "last_name": "Ali", "phone": "01011112222", "gender": "female", "join_date": TODAY.isoformat(),
        "specialization": "Yoga", "hire_date": TODAY.isoformat(), "name": "Extra", "duration_days": "30", "price": "100",
        "member_id": "1", "plan_id": "1", "start_date": TODAY.isoformat(), "amount": "10", "method": "cash",
        "subscription_id": "1", "payment_date": TODAY.isoformat()}


class RobustnessCase(WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def routes(self, method):
        """Every application route that accepts `method`, with example values for its URL parts."""
        found = []
        for rule in self.app.url_map.iter_rules():
            if rule.endpoint == "static" or method not in rule.methods or rule.endpoint == "auth.login":
                continue
            found.append(rule)
        return found

    @staticmethod
    def fill(rule, value):
        url = rule.rule
        for argument in rule.arguments:
            url = url.replace(f"<int:{argument}>", value).replace(f"<{argument}>", value)
        return url

    def assert_database_healthy(self):
        self.assertEqual(self.scalar("PRAGMA integrity_check"), "ok")
        self.assertEqual(self.conn.execute("PRAGMA foreign_key_check").fetchall(), [])


class TestStrangeAddresses(RobustnessCase):
    def test_odd_ids_in_the_address_give_404_not_500(self):
        odd = ["99999999999999999999", str(2 ** 63), str(2 ** 63 - 1), "0", "-1", "1.5", "abc", "%00", "%E2%82%AC", "٣", "²", "1e3", " 1", "1 "]
        for rule in self.routes("GET"):
            if not rule.arguments:
                continue
            for value in odd:
                response = self.client.get(self.fill(rule, value))
                self.assertLess(response.status_code, 500, (rule.rule, value))
                self.assertIn(response.status_code, (404, 405, 308, 301, 302), (rule.rule, value))
        for rule in self.routes("POST"):
            if rule.arguments:
                for value in odd:
                    self.assertLess(self.post(self.fill(rule, value)).status_code, 500, (rule.rule, value))


class TestStrangeQueryStrings(RobustnessCase):
    def test_every_page_survives_every_strange_query_value(self):
        for rule in self.routes("GET"):
            base = self.fill(rule, "1")
            for name in QUERY_NAMES:
                for value in QUICK_VALUES:
                    response = self.client.get(base, query_string={name: value})
                    self.assertLess(response.status_code, 500, (rule.rule, name, value[:30]))
        self.assert_database_healthy()


class TestStrangeForms(RobustnessCase):
    def test_every_form_survives_strange_values(self):
        before = {t: self.scalar(f"SELECT COUNT(*) FROM {t}") for t in ("members", "trainers", "membership_plans", "subscriptions", "payments")}
        for rule in self.routes("POST"):
            url = self.fill(rule, "1")
            for value in QUICK_VALUES:
                # every field filled with the strange value
                response = self.post(url, {name: value for name in FIELDS})
                self.assertLess(response.status_code, 500, (rule.rule, "all fields", value[:30]))
        self.assert_database_healthy()
        # the fuzzing may not create members/plans etc. out of garbage
        for table in ("members", "trainers", "membership_plans"):
            self.assertEqual(self.scalar(f"SELECT COUNT(*) FROM {table}"), before[table], table)

    def test_one_strange_field_in_an_otherwise_valid_form(self):
        for rule in self.routes("POST"):
            if rule.endpoint.endswith(".delete") or rule.endpoint in ("auth.logout", "plans.toggle"):
                continue
            url = self.fill(rule, "1")
            for field in FIELDS:
                for value in NASTY[::FIELD_STEP]:
                    response = self.post(url, {**GOOD, field: value})
                    self.assertLess(response.status_code, 500, (rule.rule, field, value[:30]))
        self.assert_database_healthy()

    def test_huge_requests_are_refused_politely(self):
        response = self.post("/members/new", {**GOOD, "notes": "x" * (3 * 1024 * 1024)})
        self.assertIn(response.status_code, (200, 400, 413))
        self.assertLess(response.status_code, 500)

    def test_wrong_content_types_and_missing_bodies(self):
        for rule in self.routes("POST"):
            url = self.fill(rule, "1")
            token = self.token()
            for kwargs in ({"data": b"not a form", "content_type": "application/json"}, {"json": {"a": 1}},
                           {"data": "", "content_type": "text/plain"}, {}, {"data": {"csrf_token": token}}):
                response = self.client.post(url, headers={"X-CSRF-Token": token}, **kwargs)
                self.assertLess(response.status_code, 500, (rule.rule, str(kwargs)[:40]))


if __name__ == "__main__":
    unittest.main()
