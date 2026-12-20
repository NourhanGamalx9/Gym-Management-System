"""Phase 8: randomised "monkey" test.

Hundreds of random actions (valid, invalid and forbidden) are sent through the real web routes.
After every batch the business rules that must ALWAYS be true are checked in the database.
The seeds are fixed, so a failure can be repeated exactly.
"""
import random
import sys
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import dashboard_service, report_service  # noqa: E402
from tests.helpers import TODAY, WebTestCase, log_in, token_from  # noqa: E402

FIRST = ["Ali", "Nour", "Sara", "Omar", "Hana", "Karim", "Mona", "Adel", "Laila", "Ziad", "Dina", "Amr"]
LAST = ["Hassan", "Salem", "Taha", "El-Sayed", "Fahmy", "Badr", "Ragab", "Metwally", "Eissa", "Younis"]
ACTIONS_PER_RUN = 220


class Monkey:
    def __init__(self, case, seed):
        self.case = case
        self.rnd = random.Random(seed)
        self.admin, self.admin_token = self.client("admin", "Admin@123")
        self.staff, self.staff_token = self.client("staff", "Staff@123")
        self.outcomes = {}
        self.counter = 0

    def client(self, user, password):
        client = self.case.app.test_client()
        log_in(client, user, password)
        return client, token_from(client.get("/").get_data(as_text=True))

    # ---- helpers ----------------------------------------------------------
    def send(self, name, url, data, who="admin"):
        client, token = (self.admin, self.admin_token) if who == "admin" else (self.staff, self.staff_token)
        response = client.post(url, data={**data, "csrf_token": token})
        self.case.assertLess(response.status_code, 500, f"{name}: {url} {data}")
        ok = response.status_code == 302
        self.outcomes.setdefault(name, [0, 0])[0 if ok else 1] += 1
        return response

    def pick(self, sql, params=()):
        rows = self.case.conn.execute(sql, params).fetchall()
        return self.rnd.choice(rows) if rows else None

    def date(self, low, high):
        return (TODAY + timedelta(days=self.rnd.randint(low, high))).isoformat()

    def phone(self):
        return "010" + "".join(self.rnd.choice("0123456789") for _ in range(8))

    # ---- random actions ---------------------------------------------------
    def add_member(self):
        self.counter += 1
        trainer = self.pick("SELECT id FROM trainers")
        self.send("add_member", "/members/new", {
            "first_name": self.rnd.choice(FIRST), "last_name": self.rnd.choice(LAST), "phone": self.phone(), "gender": self.rnd.choice(["male", "female", "x"]),
            "join_date": self.date(-300, 3), "trainer_id": str(trainer["id"]) if trainer and self.rnd.random() < .7 else "", "email": ""})

    def edit_member(self):
        m = self.pick("SELECT * FROM members")
        other = self.pick("SELECT phone FROM members")
        if m is None:
            return
        self.send("edit_member", f"/members/{m['id']}/edit", {
            "first_name": m["first_name"], "last_name": self.rnd.choice(LAST), "phone": other["phone"] if self.rnd.random() < .15 else m["phone"],
            "gender": m["gender"], "join_date": self.date(-400, 0) if self.rnd.random() < .5 else m["join_date"], "email": m["email"] or ""}, self.rnd.choice(["admin", "staff"]))

    def delete_member(self):
        m = self.pick("SELECT id FROM members")
        if m is None:
            return
        self.send("delete_member", f"/members/{m['id']}/delete", {}, "admin" if self.rnd.random() < .8 else "staff")

    def add_subscription(self):
        m = self.pick("SELECT id FROM members")
        if m is None:
            return
        plan = self.rnd.choice([1, 1, 2, 3, 4, 5, 6, 99])
        row = self.case.conn.execute("SELECT price FROM membership_plans WHERE id = ?", (plan,)).fetchone()
        price = row[0] if row else 100
        pay = self.rnd.random() < .7
        self.send("add_subscription", "/subscriptions/new", {
            "member_id": str(m["id"]), "plan_id": str(plan), "start_date": self.date(-150, 40), "pay_now": "1" if pay else "",
            "amount": str(round(price * self.rnd.choice([1, .5, .3, 1.01, 2]), 2)), "method": self.rnd.choice(["cash", "card", "bank_transfer", "mobile_wallet"])},
            self.rnd.choice(["admin", "staff"]))

    def renew(self):
        s = self.pick("SELECT id FROM subscriptions")
        if s:
            self.send("renew", f"/subscriptions/{s['id']}/renew", {"plan_id": str(self.rnd.choice([1, 2, 3])), "start_date": self.date(-5, 60), "pay_now": "", "method": "cash"})

    def delete_subscription(self):
        s = self.pick("SELECT id FROM subscriptions")
        if s:
            self.send("delete_subscription", f"/subscriptions/{s['id']}/delete", {}, "admin" if self.rnd.random() < .85 else "staff")

    def record_payment(self):
        s = self.pick("SELECT s.id, s.price_at_purchase - COALESCE((SELECT SUM(amount) FROM payments WHERE subscription_id = s.id), 0) AS balance FROM subscriptions s")
        if s:
            balance = max(s["balance"], 1)
            self.send("record_payment", "/payments/new", {
                "subscription_id": str(s["id"]), "amount": str(round(balance * self.rnd.choice([1, 1, .5, .1, 1.01, 3]), 2)), "payment_date": self.date(-60, 2),
                "method": self.rnd.choice(["cash", "card", "bank_transfer", "mobile_wallet", "gold"])}, self.rnd.choice(["admin", "staff"]))

    def edit_payment(self):
        p = self.pick("SELECT p.id, p.amount, p.payment_date, p.method FROM payments p")
        if p:
            self.send("edit_payment", f"/payments/{p['id']}/edit", {"amount": str(round(p["amount"] * self.rnd.choice([.5, 1, 1.5, 3]), 2)),
                                                                      "payment_date": p["payment_date"], "method": p["method"]}, self.rnd.choice(["admin", "admin", "staff"]))

    def delete_payment(self):
        p = self.pick("SELECT id FROM payments")
        if p:
            self.send("delete_payment", f"/payments/{p['id']}/delete", {}, "admin" if self.rnd.random() < .8 else "staff")

    def plan_actions(self):
        self.counter += 1
        choice = self.rnd.choice(["create", "edit", "toggle", "delete"])
        if choice == "create":
            self.send("plan_create", "/plans/new", {"name": f"Plan {self.rnd.choice(LAST)} {self.counter}", "duration_days": str(self.rnd.choice([7, 30, 90, 0, 5000])), "price": str(self.rnd.choice([50, 99.5, 0, -1])), "is_active": "1"})
        else:
            plan = self.pick("SELECT * FROM membership_plans")
            if plan is None:
                return
            if choice == "edit":
                self.send("plan_edit", f"/plans/{plan['id']}/edit", {"name": plan["name"], "duration_days": str(self.rnd.choice([plan["duration_days"], 14, 45])), "price": str(plan["price"] + self.rnd.choice([0, 10])), "is_active": "1"})
            else:
                self.send(f"plan_{choice}", f"/plans/{plan['id']}/{choice}", {})

    def trainer_actions(self):
        self.counter += 1
        choice = self.rnd.choice(["create", "edit", "delete"])
        if choice == "create":
            self.send("trainer_create", "/trainers/new", {"first_name": self.rnd.choice(FIRST), "last_name": self.rnd.choice(LAST), "phone": self.phone(), "specialization": "Yoga", "hire_date": self.date(-900, 0), "is_active": "1"})
        else:
            t = self.pick("SELECT * FROM trainers")
            if t is None:
                return
            if choice == "edit":
                self.send("trainer_edit", f"/trainers/{t['id']}/edit", {"first_name": t["first_name"], "last_name": t["last_name"], "phone": t["phone"], "specialization": t["specialization"], "hire_date": t["hire_date"], "is_active": self.rnd.choice(["1", ""])})
            else:
                self.send("trainer_delete", f"/trainers/{t['id']}/delete", {})

    def user_actions(self):
        self.counter += 1
        choice = self.rnd.choice(["create", "toggle", "reset", "edit"])
        if choice == "create":
            self.send("user_create", "/users/new", {"username": f"user{self.counter}", "full_name": "Monkey User", "role": self.rnd.choice(["staff", "admin"]),
                                                      "password": "Monkey1234", "password_confirm": "Monkey1234", "is_active": "1"})
        else:
            u = self.pick("SELECT * FROM users")
            if choice == "toggle":
                self.send("user_toggle", f"/users/{u['id']}/toggle", {})
            elif choice == "reset":
                self.send("user_reset", f"/users/{u['id']}/password", {"password": "Another1234", "password_confirm": "Another1234"})
            else:
                self.send("user_edit", f"/users/{u['id']}/edit", {"full_name": "Edited Name", "role": self.rnd.choice(["staff", "admin"]), "is_active": self.rnd.choice(["1", ""])})

    def run(self, count):
        actions = [self.add_member, self.edit_member, self.delete_member, self.add_subscription, self.add_subscription, self.add_subscription,
                   self.renew, self.delete_subscription, self.record_payment, self.record_payment, self.record_payment, self.edit_payment,
                   self.delete_payment, self.plan_actions, self.trainer_actions, self.user_actions]
        for number in range(1, count + 1):
            self.rnd.choice(actions)()
            if number % 20 == 0:
                self.case.check_invariants()


class TestMonkey(WebTestCase):
    def check_invariants(self):
        db = self.conn
        self.assertEqual(self.scalar("PRAGMA integrity_check"), "ok")
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        # 1. a member never has two subscriptions that share a day
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM subscriptions a JOIN subscriptions b ON a.member_id = b.member_id AND a.id < b.id "
                                     "AND a.start_date <= b.end_date AND b.start_date <= a.end_date"), 0, "overlapping subscriptions")
        # 2. payments never add up to more than the price of their subscription
        over = db.execute("SELECT s.id, s.price_at_purchase, SUM(p.amount) AS paid FROM subscriptions s JOIN payments p ON p.subscription_id = s.id "
                          "GROUP BY s.id HAVING SUM(p.amount) > s.price_at_purchase + 0.001").fetchall()
        self.assertEqual([tuple(r) for r in over], [], "overpaid subscriptions")
        # 3. dates make sense
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM payments p JOIN subscriptions s ON s.id = p.subscription_id JOIN members m ON m.id = s.member_id "
                                     "WHERE p.payment_date < m.join_date OR p.payment_date > ?", (TODAY.isoformat(),)), 0, "payment dated before the member joined or in the future")
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM subscriptions s JOIN members m ON m.id = s.member_id WHERE s.start_date < m.join_date"), 0,
                         "subscription starting before the member joined")
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM members WHERE join_date > ?", (TODAY.isoformat(),)), 0, "member joined in the future")
        # 4. membership ids are unique and well formed
        codes = [r[0] for r in db.execute("SELECT member_code FROM members")]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertTrue(all(c.startswith("GYM-") and c[4:].isdigit() for c in codes))
        # 5. the system always has an active administrator, and prices are positive
        self.assertGreaterEqual(self.scalar("SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1"), 1)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM subscriptions WHERE price_at_purchase <= 0"), 0)
        # 6. what the dashboard and reports show equals the data
        with self.app.test_request_context():
            dash = dashboard_service.get_dashboard_data(TODAY)
            membership = report_service.membership_report(TODAY)
        self.assertEqual(dash["stats"]["total_members"], self.scalar("SELECT COUNT(*) FROM members"))
        self.assertAlmostEqual(dash["stats"]["total_revenue"], self.scalar("SELECT COALESCE(SUM(amount), 0) FROM payments"), places=2)
        self.assertEqual(membership["stats"]["active"] + membership["stats"]["expired"] + membership["stats"]["never_subscribed"], dash["stats"]["total_members"])

    def run_seed(self, seed):
        self.app.logger.disabled = True
        monkey = Monkey(self, seed)
        monkey.run(ACTIONS_PER_RUN)
        self.check_invariants()
        successes = sum(ok for ok, _ in monkey.outcomes.values())
        failures = sum(no for _, no in monkey.outcomes.values())
        self.assertGreater(successes, 60, monkey.outcomes)                      # many actions really happened ...
        self.assertGreater(failures, 20, monkey.outcomes)                       # ... and many were correctly refused
        for page in ("/", "/members/", "/subscriptions/", "/payments/", "/reports/", "/reports/revenue", "/users/", "/plans/", "/trainers/"):
            self.assertEqual(monkey.admin.get(page).status_code, 200, page)

    def test_seed_1(self):
        self.run_seed(1)

    def test_seed_2(self):
        self.run_seed(2)

    def test_seed_3(self):
        self.run_seed(3)


if __name__ == "__main__":
    unittest.main()
