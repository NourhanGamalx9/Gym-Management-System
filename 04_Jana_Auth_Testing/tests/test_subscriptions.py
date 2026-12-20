"""Phase 6 tests: subscriptions (list/filter, create, renew, view, delete, status rules)."""
import re
import sys
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.member_status import SUBSCRIPTION_STATUS_SQL  # noqa: E402
from app.utils.dates import subscription_end_date, subscription_status  # noqa: E402
from tests.helpers import TODAY, WebTestCase  # noqa: E402

MONTHLY, QUARTERLY, SUMMER = 1, 3, 6          # plan ids in the sample data (Summer Special is inactive)


def ids_from(html):
    """Subscription ids shown in a list page (taken from the 'View' buttons)."""
    return [int(i) for i in re.findall(r'href="/subscriptions/(\d+)" title="View"', html)]


class SubscriptionTestCase(WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def all_ids(self, url):
        """Collect the ids on every page of a filtered list."""
        found, page = [], 1
        sep = "&" if "?" in url else "?"
        while True:
            html = self.html(f"{url}{sep}page={page}")
            found += ids_from(html)
            if f"page={page + 1}" not in html:
                return found
            page += 1

    def free_member(self):
        return self.scalar("SELECT id FROM members WHERE id NOT IN (SELECT member_id FROM subscriptions) LIMIT 1")

    def new_member(self, number):
        """Insert a member who has never subscribed (the sample data has only 4)."""
        cursor = self.conn.execute(
            "INSERT INTO members (member_code, first_name, last_name, phone, gender, join_date) VALUES (?, 'Test', 'Member', ?, 'male', ?)",
            (f"GYM-9{number:03d}", f"0100000{number:04d}", (TODAY - timedelta(days=30)).isoformat()))
        self.conn.commit()
        return cursor.lastrowid

    def subscription(self, **overrides):
        base = {"member_id": str(self.free_member()), "plan_id": str(MONTHLY), "start_date": TODAY.isoformat(),
                "pay_now": "1", "amount": "400", "method": "cash"}
        base.update(overrides)
        return {k: v for k, v in base.items() if v is not None}

    def expected_status(self, row, today=TODAY):
        return subscription_status(row["start_date"], row["end_date"], today)


class TestStatusRules(SubscriptionTestCase):
    def test_sql_status_matches_python_status_for_every_subscription(self):
        rows = self.conn.execute("SELECT id, start_date, end_date FROM subscriptions").fetchall()
        for offset in (-400, -30, -1, 0, 1, 5, 7, 8, 20, 100, 400):
            today = TODAY + timedelta(days=offset)
            sql = dict(self.conn.execute(f"SELECT s.id, {SUBSCRIPTION_STATUS_SQL} AS st FROM subscriptions s",
                                         {"today": today.isoformat()}).fetchall())
            for row in rows:
                self.assertEqual(sql[row["id"]], self.expected_status(row, today), (row["id"], offset))


class TestSubscriptionList(SubscriptionTestCase):
    def test_summary_chips_match_independent_counts(self):
        rows = self.conn.execute("SELECT start_date, end_date FROM subscriptions").fetchall()
        counts = {}
        for row in rows:
            counts[self.expected_status(row)] = counts.get(self.expected_status(row), 0) + 1
        html = self.html("/subscriptions/")
        valid = counts.get("active", 0) + counts.get("expiring_soon", 0)
        for label, number in (("Active", valid), ("Expiring soon", counts["expiring_soon"]),
                              ("Upcoming", counts["upcoming"]), ("Expired", counts["expired"])):
            self.assertRegex(html, rf"{label}\s*<strong>{number}</strong>")
        self.assertIn(f"of {len(rows)} subscriptions", html)

    def test_status_filters_match_independent_calculation(self):
        rows = self.conn.execute("SELECT id, start_date, end_date FROM subscriptions").fetchall()
        for status, wanted in (("active", {"active", "expiring_soon"}), ("expiring_soon", {"expiring_soon"}),
                               ("upcoming", {"upcoming"}), ("expired", {"expired"})):
            expected = sorted(r["id"] for r in rows if self.expected_status(r) in wanted)
            self.assertGreater(len(expected), 0, status)
            self.assertEqual(sorted(self.all_ids(f"/subscriptions/?status={status}")), expected, status)

    def test_payment_filters(self):
        unpaid = sorted(r[0] for r in self.conn.execute(
            "SELECT s.id FROM subscriptions s WHERE ROUND(s.price_at_purchase - COALESCE((SELECT SUM(amount) FROM payments WHERE subscription_id = s.id), 0), 2) > 0"))
        self.assertGreater(len(unpaid), 0)
        self.assertEqual(sorted(self.all_ids("/subscriptions/?payment=unpaid")), unpaid)
        paid = self.all_ids("/subscriptions/?payment=paid")
        self.assertEqual(len(paid) + len(unpaid), self.scalar("SELECT COUNT(*) FROM subscriptions"))
        self.assertFalse(set(paid) & set(unpaid))

    def test_plan_filter(self):
        expected = sorted(r[0] for r in self.conn.execute("SELECT id FROM subscriptions WHERE plan_id = ?", (QUARTERLY,)))
        self.assertEqual(sorted(self.all_ids(f"/subscriptions/?plan={QUARTERLY}")), expected)

    def test_search_by_member(self):
        member = self.conn.execute("SELECT * FROM members WHERE id IN (SELECT member_id FROM subscriptions) LIMIT 1").fetchone()
        expected = sorted(r[0] for r in self.conn.execute("SELECT id FROM subscriptions WHERE member_id = ?", (member["id"],)))
        for text in (member["member_code"], member["first_name"].lower(), member["phone"], member["last_name"][:3]):
            ids = self.all_ids(f"/subscriptions/?q={text}")
            self.assertTrue(set(expected) <= set(ids), text)
        self.assertEqual(sorted(self.all_ids(f"/subscriptions/?q={member['member_code']}")), expected)

    def test_search_and_filters_combine(self):
        member_id = self.scalar("SELECT member_id FROM subscriptions GROUP BY member_id HAVING COUNT(*) >= 3 LIMIT 1")
        code = self.scalar("SELECT member_code FROM members WHERE id = ?", (member_id,))
        rows = self.conn.execute("SELECT id, start_date, end_date FROM subscriptions WHERE member_id = ?", (member_id,)).fetchall()
        expected = sorted(r["id"] for r in rows if self.expected_status(r) == "expired")
        self.assertEqual(sorted(self.all_ids(f"/subscriptions/?q={code}&status=expired")), expected)

    def test_odd_input_does_not_crash(self):
        for query in ("status=nonsense", "plan=abc", "plan=999", "payment=maybe", "page=abc", "page=-1", "page=999",
                      "q=%25", "q=%27+OR+1%3D1+--", "q=_"):
            self.assertEqual(self.client.get(f"/subscriptions/?{query}").status_code, 200, query)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM subscriptions") > 0, True)

    def test_no_results_message_and_pagination_keeps_filters(self):
        self.assertIn("No subscriptions match your search", self.html("/subscriptions/?q=zzzz"))
        html = self.html("/subscriptions/?status=expired")
        links = re.findall(r'href="(/subscriptions/\?[^"]*page=2[^"]*)"', html)
        self.assertTrue(links)
        self.assertIn("status=expired", links[0])

    def test_renew_button_only_on_a_members_latest_subscription(self):
        member_id = self.scalar("SELECT member_id FROM subscriptions GROUP BY member_id HAVING COUNT(*) >= 2 LIMIT 1")
        code = self.scalar("SELECT member_code FROM members WHERE id = ?", (member_id,))
        html = self.html(f"/subscriptions/?q={code}")
        latest = self.scalar("SELECT id FROM subscriptions WHERE member_id = ? ORDER BY end_date DESC LIMIT 1", (member_id,))
        renew_ids = {int(i) for i in re.findall(r'href="/subscriptions/(\d+)/renew"', html)}
        self.assertEqual(renew_ids, {latest})

    def test_record_payment_button_only_when_money_is_owed(self):
        html = self.html("/subscriptions/")
        pay_ids = {int(i) for i in re.findall(r'href="/payments/new\?subscription_id=(\d+)"', html)}
        for sub_id in pay_ids:
            balance = self.scalar("SELECT price_at_purchase - COALESCE((SELECT SUM(amount) FROM payments WHERE subscription_id = s.id), 0) FROM subscriptions s WHERE id = ?", (sub_id,))
            self.assertGreater(balance, 0)

    def test_staff_can_view_and_anonymous_is_redirected(self):
        self.client = self.app.test_client()
        self.assertEqual(self.client.get("/subscriptions/").status_code, 302)
        self.login("staff")
        self.assertEqual(self.client.get("/subscriptions/").status_code, 200)


class TestCreateSubscription(SubscriptionTestCase):
    def test_form_offers_members_and_only_active_plans(self):
        html = self.html("/subscriptions/new")
        for code in self.conn.execute("SELECT member_code FROM members"):
            self.assertIn(code[0], html)                              # every member can be chosen
        self.assertIn("Monthly Basic", html)
        self.assertNotIn("Summer Special", html)
        self.assertIn(f'value="{TODAY.isoformat()}"', html)

    def test_member_can_be_preselected_from_the_link(self):
        member_id = self.free_member()
        html = self.html(f"/subscriptions/new?member_id={member_id}")
        self.assertRegex(html, rf'<option value="{member_id}" selected>')

    def test_valid_subscription_with_payment(self):
        member_id = self.free_member()
        before = self.scalar("SELECT COUNT(*) FROM payments")
        response = self.post("/subscriptions/new", self.subscription())
        self.assertEqual(response.status_code, 302)
        sub = self.conn.execute("SELECT * FROM subscriptions WHERE member_id = ?", (member_id,)).fetchone()
        self.assertEqual(sub["start_date"], TODAY.isoformat())
        self.assertEqual(sub["end_date"], (TODAY + timedelta(days=29)).isoformat())       # 30 days, end day included
        self.assertEqual((sub["plan_id"], sub["price_at_purchase"], sub["created_by"]), (MONTHLY, 400, 1))
        pay = self.conn.execute("SELECT * FROM payments WHERE subscription_id = ?", (sub["id"],)).fetchone()
        self.assertEqual((pay["amount"], pay["payment_date"], pay["method"], pay["received_by"]),
                         (400, TODAY.isoformat(), "cash", 1))
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM payments"), before + 1)
        self.assertTrue(response.headers["Location"].endswith(f"/subscriptions/{sub['id']}"))
        page = self.html(f"/subscriptions/{sub['id']}")
        self.assertIn("Subscription created. The first payment was recorded.", page)
        self.assertIn("text-success", page)                       # balance 0 shown in green

    def test_subscription_without_payment(self):
        member_id = self.free_member()
        self.post("/subscriptions/new", self.subscription(pay_now=None, amount="999", method="nonsense"))
        sub_id = self.scalar("SELECT id FROM subscriptions WHERE member_id = ?", (member_id,))
        self.assertIsNotNone(sub_id)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM payments WHERE subscription_id = ?", (sub_id,)), 0)
        self.assertIn("No payments recorded yet", self.html(f"/subscriptions/{sub_id}"))

    def test_partial_first_payment_leaves_a_balance(self):
        member_id = self.free_member()
        self.post("/subscriptions/new", self.subscription(plan_id=str(QUARTERLY), amount="500"))
        sub_id = self.scalar("SELECT id FROM subscriptions WHERE member_id = ?", (member_id,))
        self.assertEqual(self.scalar("SELECT SUM(amount) FROM payments WHERE subscription_id = ?", (sub_id,)), 500)
        self.assertIn("text-danger", self.html(f"/subscriptions/{sub_id}"))        # balance 550 in red

    def test_end_date_is_calculated_for_every_plan(self):
        for number, (plan_id, days) in enumerate(((1, 30), (2, 30), (3, 90), (4, 180), (5, 365))):
            member_id = self.new_member(number)
            self.post("/subscriptions/new", self.subscription(member_id=str(member_id), plan_id=str(plan_id), pay_now=None))
            end = self.scalar("SELECT end_date FROM subscriptions WHERE member_id = ?", (member_id,))
            self.assertEqual(end, subscription_end_date(TODAY.isoformat(), days).isoformat(), plan_id)

    def test_back_dated_start_is_allowed_and_end_date_follows_the_same_rule(self):
        member_id = self.free_member()
        self.conn.execute("UPDATE members SET join_date = '2020-01-01' WHERE id = ?", (member_id,))
        self.conn.commit()
        start = (TODAY - timedelta(days=200)).isoformat()
        self.post("/subscriptions/new", self.subscription(start_date=start, pay_now=None))
        sub = self.conn.execute("SELECT * FROM subscriptions WHERE member_id = ?", (member_id,)).fetchone()
        self.assertEqual(sub["end_date"], (TODAY - timedelta(days=200) + timedelta(days=29)).isoformat())

    def test_price_and_end_date_cannot_be_set_by_the_browser(self):
        member_id = self.free_member()
        self.post("/subscriptions/new", self.subscription(price="1", end_date="2030-01-01", price_at_purchase="1", pay_now=None))
        sub = self.conn.execute("SELECT * FROM subscriptions WHERE member_id = ?", (member_id,)).fetchone()
        self.assertEqual(sub["price_at_purchase"], 400)
        self.assertEqual(sub["end_date"], (TODAY + timedelta(days=29)).isoformat())

    def test_future_start_becomes_upcoming(self):
        member_id = self.free_member()
        start = (TODAY + timedelta(days=10)).isoformat()
        self.post("/subscriptions/new", self.subscription(start_date=start, pay_now=None))
        sub_id = self.scalar("SELECT id FROM subscriptions WHERE member_id = ?", (member_id,))
        self.assertIn("Upcoming", self.html(f"/subscriptions/{sub_id}"))

    def test_overlapping_subscription_is_rejected(self):
        row = self.conn.execute("SELECT member_id, start_date, end_date FROM subscriptions WHERE start_date <= ? AND end_date >= ? LIMIT 1",
                                (TODAY.isoformat(), TODAY.isoformat())).fetchone()
        before = self.scalar("SELECT COUNT(*) FROM subscriptions")
        for start in (TODAY.isoformat(), row["start_date"], row["end_date"]):
            response = self.post("/subscriptions/new", self.subscription(member_id=str(row["member_id"]), start_date=start, pay_now=None))
            self.assertEqual(response.status_code, 200, start)
            self.assertIn("overlaps these dates", response.get_data(as_text=True), start)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM subscriptions"), before)

    def test_starting_the_day_after_the_last_one_ends_is_allowed(self):
        row = self.conn.execute("SELECT member_id, end_date FROM subscriptions s WHERE start_date <= ? AND end_date >= ? "
                                "AND NOT EXISTS (SELECT 1 FROM subscriptions l WHERE l.member_id = s.member_id AND l.start_date > s.end_date) LIMIT 1",
                                (TODAY.isoformat(), TODAY.isoformat())).fetchone()
        start = (subscription_end_date(row["end_date"], 2)).isoformat()      # end + 1 day
        response = self.post("/subscriptions/new", self.subscription(member_id=str(row["member_id"]), start_date=start, pay_now=None))
        self.assertEqual(response.status_code, 302)

    def test_a_long_plan_cannot_swallow_a_later_subscription(self):
        """A new annual plan that would run over an existing UPCOMING subscription is rejected."""
        row = self.conn.execute("SELECT member_id, start_date FROM subscriptions WHERE start_date > ? LIMIT 1", (TODAY.isoformat(),)).fetchone()
        response = self.post("/subscriptions/new", self.subscription(member_id=str(row["member_id"]), plan_id="5", start_date=TODAY.isoformat(), pay_now=None))
        self.assertIn("overlaps", response.get_data(as_text=True))

    def test_invalid_input(self):
        member_id = self.free_member()
        joined = self.scalar("SELECT join_date FROM members WHERE id = ?", (member_id,))
        too_early = (self.conn.execute("SELECT date(?, '-1 day')", (joined,)).fetchone()[0])
        cases = [
            ({"member_id": ""}, "member_id", "choose a member"),
            ({"member_id": "9999"}, "member_id", "choose a member"),
            ({"member_id": "abc"}, "member_id", "choose a member"),
            ({"plan_id": ""}, "plan_id", "choose a plan"),
            ({"plan_id": "9999"}, "plan_id", "choose a plan"),
            ({"plan_id": str(SUMMER)}, "plan_id", "not active"),
            ({"start_date": ""}, "start_date", "Start date is required"),
            ({"start_date": "2026-02-30"}, "start_date", "valid date"),
            ({"start_date": "tomorrow"}, "start_date", "valid date"),
            ({"start_date": (TODAY + timedelta(days=400)).isoformat()}, "start_date", "more than 365 days ahead"),
            ({"start_date": too_early}, "start_date", "before the member joined"),
            ({"amount": ""}, "amount", "Payment amount is required"),
            ({"amount": "0"}, "amount", "greater than zero"),
            ({"amount": "-5"}, "amount", "at most 2 decimals"),
            ({"amount": "abc"}, "amount", "at most 2 decimals"),
            ({"amount": "400.01"}, "amount", "more than the plan price"),
            ({"method": "bitcoin"}, "method", "valid payment method"),
        ]
        before = (self.scalar("SELECT COUNT(*) FROM subscriptions"), self.scalar("SELECT COUNT(*) FROM payments"))
        for change, field, message in cases:
            with self.subTest(field=field, change=str(change)[:40]):
                response = self.post("/subscriptions/new", self.subscription(**{"member_id": str(member_id), **change}))
                html = response.get_data(as_text=True)
                self.assertEqual(response.status_code, 200)
                self.assertIn(message, html)
                self.assertIn("is-invalid", html)
                self.assertEqual((self.scalar("SELECT COUNT(*) FROM subscriptions"), self.scalar("SELECT COUNT(*) FROM payments")), before)

    def test_staff_can_create(self):
        self.client = self.app.test_client()
        self.login("staff")
        self.assertEqual(self.post("/subscriptions/new", self.subscription()).status_code, 302)
        self.assertEqual(self.scalar("SELECT created_by FROM subscriptions ORDER BY id DESC LIMIT 1"), 2)

    def test_csrf_is_required(self):
        before = self.scalar("SELECT COUNT(*) FROM subscriptions")
        self.assertEqual(self.post("/subscriptions/new", self.subscription(), token=False).status_code, 400)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM subscriptions"), before)

    def test_double_submit_creates_only_one(self):
        data = self.subscription()
        self.post("/subscriptions/new", data)
        second = self.post("/subscriptions/new", data)
        self.assertEqual(second.status_code, 200)
        self.assertIn("overlaps", second.get_data(as_text=True))
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM subscriptions WHERE member_id = ?", (int(data["member_id"]),)), 1)

    def test_everything_is_rolled_back_if_the_payment_cannot_be_saved(self):
        """Subscription and first payment are one step: if the payment fails, no subscription is left."""
        self.app.logger.disabled = True                 # the expected error is not interesting in the test output
        self.conn.execute("CREATE TRIGGER block_payments BEFORE INSERT ON payments BEGIN SELECT RAISE(ABORT, 'disk full'); END")
        self.conn.commit()
        before = self.scalar("SELECT COUNT(*) FROM subscriptions")
        response = self.post("/subscriptions/new", self.subscription())
        self.assertEqual(response.status_code, 500)
        self.assertIn("Database problem", response.get_data(as_text=True))
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM subscriptions"), before)
        self.conn.execute("DROP TRIGGER block_payments")
        self.conn.commit()
        self.assertEqual(self.post("/subscriptions/new", self.subscription()).status_code, 302)   # database not left locked

    def test_anonymous_is_redirected(self):
        anonymous = self.app.test_client()
        self.assertEqual(anonymous.get("/subscriptions/new").status_code, 302)


class TestRenew(SubscriptionTestCase):
    def active_latest(self):
        return self.conn.execute(
            "SELECT s.* FROM subscriptions s WHERE s.start_date <= ? AND s.end_date >= ? AND s.plan_id IN (1, 2, 3, 4, 5) "
            "AND NOT EXISTS (SELECT 1 FROM subscriptions l WHERE l.member_id = s.member_id AND l.end_date > s.end_date) "
            "ORDER BY s.id LIMIT 1", (TODAY.isoformat(), TODAY.isoformat())).fetchone()

    def expired_latest(self):
        return self.conn.execute(
            "SELECT s.* FROM subscriptions s WHERE s.end_date < ? AND s.plan_id IN (1, 2, 3, 4, 5) "
            "AND NOT EXISTS (SELECT 1 FROM subscriptions l WHERE l.member_id = s.member_id AND l.end_date > s.end_date) "
            "ORDER BY s.id LIMIT 1", (TODAY.isoformat(),)).fetchone()

    def test_active_member_renewal_starts_the_day_after_it_ends(self):
        sub = self.active_latest()
        html = self.html(f"/subscriptions/{sub['id']}/renew")
        expected_start = subscription_end_date(sub["end_date"], 2).isoformat()
        self.assertIn(f'value="{expected_start}"', html)
        self.assertRegex(html, rf'<option value="{sub["plan_id"]}"[^>]*selected')
        self.assertIn(f'name="member_id" value="{sub["member_id"]}"', html)
        self.assertIn("Previous subscription", html)

    def test_expired_member_renewal_starts_today(self):
        sub = self.expired_latest()
        self.assertIn(f'value="{TODAY.isoformat()}"', self.html(f"/subscriptions/{sub['id']}/renew"))

    def test_renewing_creates_a_new_subscription_and_keeps_the_old_one(self):
        sub = self.expired_latest()
        old = dict(self.conn.execute("SELECT * FROM subscriptions WHERE id = ?", (sub["id"],)).fetchone())
        response = self.post(f"/subscriptions/{sub['id']}/renew", {
            "plan_id": str(QUARTERLY), "start_date": TODAY.isoformat(), "pay_now": "1", "amount": "1050", "method": "card"})
        self.assertEqual(response.status_code, 302)
        new = self.conn.execute("SELECT * FROM subscriptions WHERE member_id = ? ORDER BY id DESC LIMIT 1", (sub["member_id"],)).fetchone()
        self.assertNotEqual(new["id"], sub["id"])
        self.assertEqual((new["plan_id"], new["start_date"], new["end_date"]), (QUARTERLY, TODAY.isoformat(), (TODAY + timedelta(days=89)).isoformat()))
        self.assertEqual(dict(self.conn.execute("SELECT * FROM subscriptions WHERE id = ?", (sub["id"],)).fetchone()), old)
        self.assertIn("Subscription renewed.", self.html(f"/subscriptions/{new['id']}"))
        status = self.scalar(f"SELECT status FROM (SELECT CASE WHEN EXISTS (SELECT 1 FROM subscriptions s WHERE s.member_id = ? AND s.start_date <= ? AND s.end_date >= ?) THEN 'active' ELSE 'x' END AS status)",
                            (sub["member_id"], TODAY.isoformat(), TODAY.isoformat()))
        self.assertEqual(status, "active")

    def test_early_renewal_is_upcoming_and_does_not_overlap(self):
        sub = self.active_latest()
        start = subscription_end_date(sub["end_date"], 2).isoformat()
        self.assertEqual(self.post(f"/subscriptions/{sub['id']}/renew", {"plan_id": "1", "start_date": start, "method": "cash"}).status_code, 302)
        new_id = self.scalar("SELECT MAX(id) FROM subscriptions")
        self.assertIn("Upcoming", self.html(f"/subscriptions/{new_id}"))

    def test_renewal_that_overlaps_is_rejected(self):
        sub = self.active_latest()
        response = self.post(f"/subscriptions/{sub['id']}/renew", {"plan_id": "1", "start_date": TODAY.isoformat(), "method": "cash"})
        self.assertIn("overlaps", response.get_data(as_text=True))

    def test_member_cannot_be_changed_when_renewing(self):
        sub = self.expired_latest()
        other = self.free_member()
        self.post(f"/subscriptions/{sub['id']}/renew", {"member_id": str(other), "plan_id": "1", "start_date": TODAY.isoformat(), "method": "cash"})
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM subscriptions WHERE member_id = ?", (other,)), 0)
        self.assertEqual(self.scalar("SELECT member_id FROM subscriptions ORDER BY id DESC LIMIT 1"), sub["member_id"])

    def test_renewing_a_discontinued_plan_asks_for_a_new_choice(self):
        sub = self.conn.execute("SELECT s.* FROM subscriptions s WHERE plan_id = ? "
                                "AND NOT EXISTS (SELECT 1 FROM subscriptions l WHERE l.member_id = s.member_id AND l.end_date > s.end_date) LIMIT 1", (SUMMER,)).fetchone()
        if sub is None:
            self.skipTest("no latest Summer Special subscription in the sample data")
        html = self.html(f"/subscriptions/{sub['id']}/renew")
        self.assertNotIn("Summer Special - 60", html)

    def test_renewing_an_older_subscription_still_starts_after_the_members_last_one(self):
        member_id = self.scalar("SELECT member_id FROM subscriptions GROUP BY member_id HAVING COUNT(*) >= 2 LIMIT 1")
        first = self.scalar("SELECT id FROM subscriptions WHERE member_id = ? ORDER BY start_date LIMIT 1", (member_id,))
        last_end = self.scalar("SELECT MAX(end_date) FROM subscriptions WHERE member_id = ?", (member_id,))
        expected = max(subscription_end_date(last_end, 2), TODAY).isoformat()
        self.assertIn(f'value="{expected}"', self.html(f"/subscriptions/{first}/renew"))

    def test_staff_can_renew_and_missing_is_404(self):
        sub = self.expired_latest()
        self.client = self.app.test_client()
        self.login("staff")
        self.assertEqual(self.post(f"/subscriptions/{sub['id']}/renew", {"plan_id": "1", "start_date": TODAY.isoformat(), "method": "cash"}).status_code, 302)
        self.assertEqual(self.client.get("/subscriptions/9999/renew").status_code, 404)

    def test_invalid_renewal_shows_errors(self):
        sub = self.expired_latest()
        html = self.post(f"/subscriptions/{sub['id']}/renew", {"plan_id": "", "start_date": "bad", "method": "cash"}).get_data(as_text=True)
        self.assertIn("choose a plan", html)
        self.assertIn("valid date", html)


class TestSubscriptionDetailAndDelete(SubscriptionTestCase):
    def test_detail_shows_money_and_payments(self):
        sub_id = self.scalar("SELECT subscription_id FROM payments GROUP BY subscription_id HAVING COUNT(*) >= 1 LIMIT 1")
        sub = self.conn.execute("SELECT s.*, m.first_name, m.member_code FROM subscriptions s JOIN members m ON m.id = s.member_id WHERE s.id = ?", (sub_id,)).fetchone()
        paid = self.scalar("SELECT SUM(amount) FROM payments WHERE subscription_id = ?", (sub_id,))
        html = self.html(f"/subscriptions/{sub_id}")
        for text in (sub["first_name"], sub["member_code"], f"{int(sub['price_at_purchase']):,}", f"{int(paid):,}", "Payments for this subscription"):
            self.assertIn(text, html)
        self.assertEqual(html.count("<tr>") - 1, self.scalar("SELECT COUNT(*) FROM payments WHERE subscription_id = ?", (sub_id,)))

    def test_missing_subscription_is_404_and_anonymous_redirected(self):
        self.assertEqual(self.client.get("/subscriptions/9999").status_code, 404)
        self.assertEqual(self.app.test_client().get("/subscriptions/1").status_code, 302)

    def test_admin_can_delete_a_subscription_without_payments(self):
        self.post("/subscriptions/new", self.subscription(pay_now=None))
        sub_id = self.scalar("SELECT MAX(id) FROM subscriptions")
        self.assertIn("data-confirm=", self.html(f"/subscriptions/{sub_id}"))
        response = self.post(f"/subscriptions/{sub_id}/delete", follow_redirects=True)
        self.assertIn("Subscription deleted", response.get_data(as_text=True))
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM subscriptions WHERE id = ?", (sub_id,)), 0)

    def test_subscription_with_payments_cannot_be_deleted(self):
        sub_id = self.scalar("SELECT subscription_id FROM payments LIMIT 1")
        page = self.html(f"/subscriptions/{sub_id}")
        self.assertNotIn(f"/subscriptions/{sub_id}/delete", page)
        response = self.post(f"/subscriptions/{sub_id}/delete", follow_redirects=True)
        self.assertIn("payment(s) recorded", response.get_data(as_text=True))
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM subscriptions WHERE id = ?", (sub_id,)), 1)

    def test_staff_cannot_delete(self):
        self.post("/subscriptions/new", self.subscription(pay_now=None))
        sub_id = self.scalar("SELECT MAX(id) FROM subscriptions")
        self.client = self.app.test_client()
        self.login("staff")
        self.assertNotIn("/delete", self.html(f"/subscriptions/{sub_id}"))
        self.assertEqual(self.post(f"/subscriptions/{sub_id}/delete").status_code, 403)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM subscriptions WHERE id = ?", (sub_id,)), 1)

    def test_delete_needs_csrf_and_post(self):
        self.assertEqual(self.client.get("/subscriptions/1/delete").status_code, 405)
        self.assertEqual(self.post("/subscriptions/1/delete", token=False).status_code, 400)
        self.assertEqual(self.post("/subscriptions/9999/delete").status_code, 404)

    def test_member_page_links_to_new_subscription_and_to_each_subscription(self):
        member_id = self.scalar("SELECT member_id FROM subscriptions LIMIT 1")
        html = self.html(f"/members/{member_id}")
        self.assertIn(f"/subscriptions/new?member_id={member_id}", html)
        sub_id = self.scalar("SELECT id FROM subscriptions WHERE member_id = ? LIMIT 1", (member_id,))
        self.assertIn(f'href="/subscriptions/{sub_id}"', html)


if __name__ == "__main__":
    unittest.main()
