"""Phase 8: role verification. Every route x every role (anonymous, staff, admin), compared with
the permission matrix, plus checks that a refused request changes nothing."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.helpers import TODAY, WebTestCase, log_in, token_from  # noqa: E402
from tests.permission_matrix import MATRIX, as_markdown  # noqa: E402

DATA_TABLES = ("users", "members", "trainers", "membership_plans", "subscriptions", "payments")
SKIP_METHODS = {"HEAD", "OPTIONS"}
ROLES = ("anonymous", "staff", "admin")
GOOD_FORM = {"first_name": "Zed", "last_name": "Tester", "phone": "01077778888", "gender": "male", "join_date": TODAY.isoformat(),
             "name": "Perm Plan", "duration_days": "30", "price": "100", "specialization": "Yoga", "hire_date": TODAY.isoformat(),
             "username": "perm.user", "full_name": "Perm User", "role": "staff", "password": "Secret123", "password_confirm": "Secret123",
             "member_id": "1", "plan_id": "1", "start_date": TODAY.isoformat(), "amount": "1", "method": "cash",
             "payment_date": TODAY.isoformat(), "subscription_id": "1", "current_password": "x", "is_active": "1"}


class PermissionTestCase(WebTestCase):
    def routes(self):
        return [(rule, method) for rule in self.app.url_map.iter_rules() if rule.endpoint != "static"
                for method in sorted(rule.methods - SKIP_METHODS)]

    def url(self, rule):
        url = rule.rule
        for argument in rule.arguments:
            url = url.replace(f"<int:{argument}>", "1")
        return url

    def snapshot(self):
        return {table: [tuple(r) for r in self.conn.execute(f"SELECT * FROM {table} ORDER BY 1")] for table in DATA_TABLES}

    def client_for(self, role):
        client = self.app.test_client()
        if role == "anonymous":
            return client, token_from(client.get("/login").get_data(as_text=True))
        log_in(client, "admin" if role == "admin" else "staff", "Admin@123" if role == "admin" else "Staff@123")
        return client, token_from(client.get("/").get_data(as_text=True))

    @staticmethod
    def refused(response):
        """Refused = '403 Access denied' or sent to the login page."""
        return response.status_code == 403 or (response.status_code == 302 and "/login" in response.headers.get("Location", "")
                                               and "next=" in response.headers.get("Location", ""))


class TestMatrixIsComplete(PermissionTestCase):
    def test_every_route_is_in_the_matrix_and_nothing_extra(self):
        actual = {(rule.endpoint, method) for rule, method in self.routes()}
        self.assertEqual(sorted(actual - set(MATRIX)), [], "routes missing from the permission matrix")
        self.assertEqual(sorted(set(MATRIX) - actual), [], "matrix entries without a route")

    def test_documentation_table_matches_the_matrix(self):
        urls = {rule.endpoint: rule.rule.replace("<int:", "<") for rule, _ in self.routes()}
        table = as_markdown(urls)
        self.assertEqual(table.count("\n"), len(MATRIX) + 2)
        doc = Path(__file__).resolve().parents[1] / "docs" / "PERMISSIONS.md"
        if doc.exists():
            self.assertIn(table, doc.read_text(encoding="utf-8"), "docs/PERMISSIONS.md is out of date: run scripts/make_permissions_doc.py")


class TestEveryRouteForEveryRole(PermissionTestCase):
    def test_matrix_against_real_behaviour(self):
        problems = []
        for rule, method in self.routes():
            allowed_roles = MATRIX[(rule.endpoint, method)]
            for role in ROLES:
                self.setUp()                                   # a fresh database and app for every single request
                client, token = self.client_for(role)
                before = self.snapshot()
                data = {**GOOD_FORM, "csrf_token": token}
                response = client.get(self.url(rule)) if method == "GET" else client.post(self.url(rule), data=data)
                refused = self.refused(response)
                if role in allowed_roles and refused:
                    problems.append(f"{role} should be ALLOWED on {method} {rule.rule} but was refused ({response.status_code})")
                if role not in allowed_roles and not refused:
                    problems.append(f"{role} should be REFUSED on {method} {rule.rule} but got {response.status_code}")
                if role not in allowed_roles and self.snapshot() != before:
                    problems.append(f"{role} changed data through {method} {rule.rule} although refused")
                self.assertLess(response.status_code, 500, (role, method, rule.rule))
        self.assertEqual(problems, [])

    def test_every_post_route_refuses_a_missing_or_wrong_csrf_token(self):
        self.login()
        for rule, method in self.routes():
            if method != "POST" or rule.endpoint == "auth.login":
                continue
            before = self.snapshot()
            for data in ({}, {"csrf_token": "wrong"}, {**GOOD_FORM}, {**GOOD_FORM, "csrf_token": ""}):
                self.assertEqual(self.client.post(self.url(rule), data=data).status_code, 400, (rule.rule, list(data)))
            self.assertEqual(self.snapshot(), before, rule.rule)

    def test_post_only_routes_refuse_get(self):
        self.login()
        for rule, _ in self.routes():
            if "GET" not in rule.methods:
                self.assertEqual(self.client.get(self.url(rule)).status_code, 405, rule.rule)

    def test_logged_out_user_gets_no_data_back(self):
        """After logout every protected page sends the person to the login page."""
        self.login()
        token = self.token()
        self.client.post("/logout", data={"csrf_token": token})
        for rule, method in self.routes():
            if method == "GET" and MATRIX[(rule.endpoint, method)] != frozenset({"anonymous", "staff", "admin"}):
                response = self.client.get(self.url(rule))
                self.assertEqual(response.status_code, 302, rule.rule)
                self.assertIn("/login", response.headers["Location"])


class TestStaffDailyWorkStillWorks(PermissionTestCase):
    """The restrictions must not get in the way of what staff really do all day."""

    def test_a_staff_member_can_run_the_front_desk(self):
        client, token = self.client_for("staff")
        post = lambda url, data: client.post(url, data={**data, "csrf_token": token})            # noqa: E731
        response = post("/members/new", {"first_name": "Front", "last_name": "Desk", "phone": "01055554444", "gender": "male", "join_date": TODAY.isoformat()})
        self.assertEqual(response.status_code, 302)
        member_id = int(response.headers["Location"].rsplit("/", 1)[1])
        response = post("/subscriptions/new", {"member_id": str(member_id), "plan_id": "1", "start_date": TODAY.isoformat(), "pay_now": "1", "amount": "100", "method": "cash"})
        self.assertEqual(response.status_code, 302)
        sub_id = int(response.headers["Location"].rsplit("/", 1)[1])
        self.assertEqual(post("/payments/new", {"subscription_id": str(sub_id), "amount": "300", "payment_date": TODAY.isoformat(), "method": "card"}).status_code, 302)
        self.assertEqual(post(f"/members/{member_id}/edit", {"first_name": "Front", "last_name": "Desker", "phone": "01055554444", "gender": "male", "join_date": TODAY.isoformat()}).status_code, 302)
        self.assertEqual(post(f"/subscriptions/{sub_id}/renew", {"plan_id": "1", "start_date": TODAY.isoformat(), "method": "cash"}).status_code, 200)   # overlaps: friendly error
        for url in ("/", "/members/", "/subscriptions/", "/payments/", "/trainers/", "/plans/", "/reports/", "/reports/membership.csv"):
            self.assertEqual(client.get(url).status_code, 200, url)
        self.assertEqual(self.scalar("SELECT balance FROM (SELECT s.price_at_purchase - SUM(p.amount) AS balance FROM subscriptions s JOIN payments p ON p.subscription_id = s.id WHERE s.id = ?)", (sub_id,)), 0)


if __name__ == "__main__":
    unittest.main()
