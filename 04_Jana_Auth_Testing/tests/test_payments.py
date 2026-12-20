"""Phase 6 tests: payments (history, search/filters, recording, overpayment protection, corrections)."""
import re
import sys
import threading
import time
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import payment_service  # noqa: E402
from tests.helpers import TODAY, WebTestCase, log_in, token_from  # noqa: E402


def payment_ids(html):
    """Payment ids in a list page (from the 'Delete' / 'Correct' links)."""
    return [int(i) for i in re.findall(r'href="/payments/(\d+)/edit"', html)]


class PaymentTestCase(WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def balance(self, sub_id):
        return round(self.scalar("SELECT s.price_at_purchase - COALESCE((SELECT SUM(amount) FROM payments WHERE subscription_id = s.id), 0) "
                                 "FROM subscriptions s WHERE id = ?", (sub_id,)), 2)

    def owing(self):
        """A subscription that still has a balance to pay."""
        return self.scalar("SELECT s.id FROM subscriptions s WHERE s.price_at_purchase - COALESCE((SELECT SUM(amount) FROM payments WHERE subscription_id = s.id), 0) > 0.005 ORDER BY s.id LIMIT 1")

    def fully_paid(self):
        return self.scalar("SELECT s.id FROM subscriptions s WHERE ABS(s.price_at_purchase - COALESCE((SELECT SUM(amount) FROM payments WHERE subscription_id = s.id), 0)) < 0.005 LIMIT 1")

    def unpaid_subscription(self, price_plan=1):
        """A brand-new subscription (no payments) to experiment with."""
        member_id = self.scalar("SELECT id FROM members WHERE id NOT IN (SELECT member_id FROM subscriptions) LIMIT 1")
        self.post("/subscriptions/new", {"member_id": str(member_id), "plan_id": str(price_plan), "start_date": TODAY.isoformat(), "method": "cash"})
        return self.scalar("SELECT id FROM subscriptions WHERE member_id = ?", (member_id,))

    def pay(self, sub_id, amount, **extra):
        data = {"subscription_id": str(sub_id), "amount": str(amount), "payment_date": TODAY.isoformat(), "method": "cash"}
        data.update(extra)
        return self.post("/payments/new", data)

    def all_payment_ids(self, url):
        found, page = [], 1
        sep = "&" if "?" in url else "?"
        while True:
            html = self.html(f"{url}{sep}page={page}")
            found += payment_ids(html)
            if f"page={page + 1}" not in html:
                return found
            page += 1


class TestPaymentList(PaymentTestCase):
    def test_total_and_count_cover_all_pages(self):
        html = self.html("/payments/")
        count, total = self.conn.execute("SELECT COUNT(*), SUM(amount) FROM payments").fetchone()
        self.assertIn(f"{count} payments", html)
        self.assertIn(f"{int(total):,}", html)
        self.assertEqual(len(payment_ids(html)), 15)               # one page shows 15 rows only

    def test_newest_first(self):
        ids = payment_ids(self.html("/payments/"))
        dates = [self.scalar("SELECT payment_date FROM payments WHERE id = ?", (i,)) for i in ids]
        self.assertEqual(dates, sorted(dates, reverse=True))

    def test_method_filter(self):
        for method in ("cash", "card", "bank_transfer", "mobile_wallet"):
            expected = sorted(r[0] for r in self.conn.execute("SELECT id FROM payments WHERE method = ?", (method,)))
            self.assertGreater(len(expected), 0, method)
            self.assertEqual(sorted(self.all_payment_ids(f"/payments/?method={method}")), expected, method)

    def test_date_range_filter_is_inclusive(self):
        d_from, d_to = (TODAY - timedelta(days=60)).isoformat(), (TODAY - timedelta(days=20)).isoformat()
        expected = sorted(r[0] for r in self.conn.execute("SELECT id FROM payments WHERE payment_date >= ? AND payment_date <= ?", (d_from, d_to)))
        self.assertGreater(len(expected), 0)
        self.assertEqual(sorted(self.all_payment_ids(f"/payments/?date_from={d_from}&date_to={d_to}")), expected)
        day = self.scalar("SELECT payment_date FROM payments LIMIT 1")
        one_day = sorted(r[0] for r in self.conn.execute("SELECT id FROM payments WHERE payment_date = ?", (day,)))
        self.assertEqual(sorted(self.all_payment_ids(f"/payments/?date_from={day}&date_to={day}")), one_day)

    def test_total_reflects_the_filter(self):
        d_from = (TODAY - timedelta(days=30)).isoformat()
        total = self.scalar("SELECT SUM(amount) FROM payments WHERE payment_date >= ?", (d_from,))
        count = self.scalar("SELECT COUNT(*) FROM payments WHERE payment_date >= ?", (d_from,))
        html = self.html(f"/payments/?date_from={d_from}")
        self.assertIn(f"{count} payments found", html)
        self.assertIn(f"<strong>{int(total):,} EGP</strong>", html)

    def test_search_by_member_and_combined_filters(self):
        member = self.conn.execute("SELECT * FROM members WHERE id IN (SELECT member_id FROM subscriptions s JOIN payments p ON p.subscription_id = s.id) LIMIT 1").fetchone()
        expected = sorted(r[0] for r in self.conn.execute(
            "SELECT p.id FROM payments p JOIN subscriptions s ON s.id = p.subscription_id WHERE s.member_id = ?", (member["id"],)))
        self.assertEqual(sorted(self.all_payment_ids(f"/payments/?q={member['member_code']}")), expected)
        for text in (member["first_name"].lower(), member["phone"], member["last_name"][:3]):
            self.assertTrue(set(expected) <= set(self.all_payment_ids(f"/payments/?q={text}")), text)
        method = self.scalar("SELECT method FROM payments WHERE id = ?", (expected[0],))
        combined = self.all_payment_ids(f"/payments/?q={member['member_code']}&method={method}")
        self.assertEqual(sorted(combined), sorted(r[0] for r in self.conn.execute(
            "SELECT p.id FROM payments p JOIN subscriptions s ON s.id = p.subscription_id WHERE s.member_id = ? AND p.method = ?", (member["id"], method))))

    def test_odd_input_does_not_crash(self):
        for query in ("method=gold", "date_from=abc", "date_to=2026-02-30", "page=abc", "page=-4", "page=999", "q=%25", "q=%27+OR+1%3D1+--"):
            self.assertEqual(self.client.get(f"/payments/?{query}").status_code, 200, query)
        self.assertIn("No payments match your search", self.html("/payments/?q=zzzzzz"))
        self.assertIn(f"{self.scalar('SELECT COUNT(*) FROM payments')} payments", self.html("/payments/?date_from=abc"))   # bad dates are ignored

    def test_pagination_keeps_filters(self):
        html = self.html("/payments/?method=cash")
        links = re.findall(r'href="(/payments/\?[^"]*page=2[^"]*)"', html)
        self.assertTrue(links)
        self.assertIn("method=cash", links[0])

    def test_buttons_depend_on_role(self):
        html = self.html("/payments/")
        self.assertIn('title="Delete"', html)
        self.assertIn('title="Correct"', html)
        self.client = self.app.test_client()
        self.login("staff")
        html = self.html("/payments/")
        self.assertNotIn('title="Delete"', html)
        self.assertNotIn('title="Correct"', html)
        self.assertIn("Record payment", html)

    def test_anonymous_is_redirected(self):
        self.assertEqual(self.app.test_client().get("/payments/").status_code, 302)


class TestRecordPayment(PaymentTestCase):
    def test_form_lists_only_subscriptions_with_a_balance(self):
        html = self.html("/payments/new")
        listed = {int(i) for i in re.findall(r'<option value="(\d+)" data-balance', html)}
        expected = {r[0] for r in self.conn.execute(
            "SELECT s.id FROM subscriptions s WHERE ROUND(s.price_at_purchase - COALESCE((SELECT SUM(amount) FROM payments WHERE subscription_id = s.id), 0), 2) > 0")}
        self.assertEqual(listed, expected)
        self.assertNotIn(self.fully_paid(), listed)

    def test_link_from_subscription_prefills_subscription_and_balance(self):
        sub_id = self.owing()
        html = self.html(f"/payments/new?subscription_id={sub_id}")
        self.assertRegex(html, rf'<option value="{sub_id}" data-balance="[^"]+" selected>')
        self.assertIn(f'value="{self.balance(sub_id):g}"', html)

    def test_link_for_a_fully_paid_subscription_redirects_with_a_message(self):
        sub_id = self.fully_paid()
        response = self.client.get(f"/payments/new?subscription_id={sub_id}")
        self.assertEqual(response.status_code, 302)
        self.assertIn(f"/subscriptions/{sub_id}", response.headers["Location"])
        self.assertIn("already fully paid", self.html(f"/subscriptions/{sub_id}"))

    def test_valid_payment_is_saved_and_updates_the_balance(self):
        sub_id = self.owing()
        before = self.balance(sub_id)
        response = self.pay(sub_id, 10, method="card")
        self.assertEqual(response.status_code, 302)
        pay = self.conn.execute("SELECT * FROM payments ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual((pay["subscription_id"], pay["amount"], pay["method"], pay["payment_date"], pay["received_by"]),
                         (sub_id, 10, "card", TODAY.isoformat(), 1))
        self.assertEqual(self.balance(sub_id), round(before - 10, 2))
        self.assertIn("Payment recorded", self.html(f"/subscriptions/{sub_id}"))

    def test_the_exact_remaining_balance_is_accepted_and_closes_the_subscription(self):
        sub_id = self.owing()
        self.assertEqual(self.pay(sub_id, f"{self.balance(sub_id):g}").status_code, 302)
        self.assertEqual(self.balance(sub_id), 0)
        self.assertNotIn(f'<option value="{sub_id}" data-balance', self.html("/payments/new"))

    def test_one_cent_too_much_is_rejected(self):
        sub_id = self.owing()
        before = self.scalar("SELECT COUNT(*) FROM payments")
        html = self.pay(sub_id, f"{self.balance(sub_id) + 0.01:.2f}").get_data(as_text=True)
        self.assertIn("more than the remaining balance", html)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM payments"), before)

    def test_instalments_with_cents_add_up_exactly(self):
        sub_id = self.unpaid_subscription()                     # price 400
        for amount in ("133.33", "133.33", "133.34"):
            self.assertEqual(self.pay(sub_id, amount).status_code, 302, amount)
        self.assertEqual(self.balance(sub_id), 0)
        self.assertIn("more than the remaining balance", self.pay(sub_id, "0.01").get_data(as_text=True))

    def test_payment_for_a_fully_paid_subscription_is_rejected(self):
        sub_id = self.fully_paid()
        before = self.scalar("SELECT COUNT(*) FROM payments")
        html = self.pay(sub_id, 1).get_data(as_text=True)
        self.assertIn("more than the remaining balance", html)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM payments"), before)

    def test_invalid_input(self):
        sub_id = self.owing()
        joined = self.scalar("SELECT m.join_date FROM subscriptions s JOIN members m ON m.id = s.member_id WHERE s.id = ?", (sub_id,))
        before_join = self.conn.execute("SELECT date(?, '-1 day')", (joined,)).fetchone()[0]
        cases = [
            ({"subscription_id": ""}, "choose a subscription"), ({"subscription_id": "9999"}, "choose a subscription"),
            ({"subscription_id": "abc"}, "choose a subscription"),
            ({"amount": ""}, "Amount is required"), ({"amount": "0"}, "greater than zero"), ({"amount": "-5"}, "at most 2 decimals"),
            ({"amount": "abc"}, "at most 2 decimals"), ({"amount": "1.234"}, "at most 2 decimals"), ({"amount": "1e3"}, "at most 2 decimals"),
            ({"payment_date": ""}, "Payment date is required"), ({"payment_date": "2026-02-30"}, "valid date"),
            ({"payment_date": (TODAY + timedelta(days=1)).isoformat()}, "future"),
            ({"payment_date": before_join}, "before the member joined"),
            ({"method": "bitcoin"}, "valid payment method"), ({"method": ""}, "valid payment method"),
        ]
        before = self.scalar("SELECT COUNT(*) FROM payments")
        for change, message in cases:
            with self.subTest(change=str(change)):
                data = {"subscription_id": str(sub_id), "amount": "5", "payment_date": TODAY.isoformat(), "method": "cash", **change}
                response = self.post("/payments/new", data)
                html = response.get_data(as_text=True)
                self.assertEqual(response.status_code, 200)
                self.assertIn(message, html)
                self.assertIn("is-invalid", html)
                self.assertEqual(self.scalar("SELECT COUNT(*) FROM payments"), before)

    def test_staff_can_record_payments(self):
        sub_id = self.owing()
        self.client = self.app.test_client()
        self.login("staff")
        self.assertEqual(self.pay(sub_id, 5).status_code, 302)
        self.assertEqual(self.scalar("SELECT received_by FROM payments ORDER BY id DESC LIMIT 1"), 2)

    def test_csrf_is_required(self):
        before = self.scalar("SELECT COUNT(*) FROM payments")
        self.assertEqual(self.post("/payments/new", {"subscription_id": str(self.owing()), "amount": "5", "payment_date": TODAY.isoformat(), "method": "cash"}, token=False).status_code, 400)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM payments"), before)

    def test_double_click_cannot_pay_the_same_balance_twice(self):
        sub_id = self.unpaid_subscription()
        first = self.pay(sub_id, 400)
        second = self.pay(sub_id, 400)
        self.assertEqual(first.status_code, 302)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(self.scalar("SELECT SUM(amount) FROM payments WHERE subscription_id = ?", (sub_id,)), 400)

    def test_two_people_paying_at_the_same_moment_cannot_overpay(self):
        """Two requests are sent at the same time for the whole price: exactly one may succeed."""
        sub_id = self.unpaid_subscription()
        clients = []
        for _ in range(2):
            client = self.app.test_client()
            log_in(client, "staff", "Staff@123")
            clients.append((client, token_from(client.get("/").get_data(as_text=True))))
        barrier, results = threading.Barrier(2), []

        def send(client, token):
            barrier.wait()
            response = client.post("/payments/new", data={"subscription_id": str(sub_id), "amount": "400",
                                                          "payment_date": TODAY.isoformat(), "method": "cash", "csrf_token": token})
            results.append(response.status_code)

        # Pause for a moment between "check the balance" and "save", so both requests are really
        # inside that window at the same time. Only the database write lock keeps them apart.
        original = payment_service._check_balance_again

        def slow_check(*args, **kwargs):
            original(*args, **kwargs)
            time.sleep(0.3)

        threads = [threading.Thread(target=send, args=pair) for pair in clients]
        with mock.patch.object(payment_service, "_check_balance_again", slow_check):
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(sorted(results), [200, 302])
        self.assertEqual(self.scalar("SELECT SUM(amount) FROM payments WHERE subscription_id = ?", (sub_id,)), 400)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM payments WHERE subscription_id = ?", (sub_id,)), 1)

    def test_payments_never_exceed_prices_anywhere(self):
        rows = self.conn.execute("SELECT s.price_at_purchase AS price, COALESCE(SUM(p.amount), 0) AS paid FROM subscriptions s LEFT JOIN payments p ON p.subscription_id = s.id GROUP BY s.id").fetchall()
        self.assertTrue(all(r["paid"] <= r["price"] + 0.001 for r in rows))


class TestCorrectAndDeletePayment(PaymentTestCase):
    def setUp(self):
        super().setUp()
        self.sub_id = self.unpaid_subscription(price_plan=3)         # quarterly, price 1050
        self.pay(self.sub_id, 500)
        self.payment_id = self.scalar("SELECT id FROM payments WHERE subscription_id = ?", (self.sub_id,))

    def edit(self, **changes):
        data = {"amount": "500", "payment_date": TODAY.isoformat(), "method": "cash"}
        data.update(changes)
        return self.post(f"/payments/{self.payment_id}/edit", data)

    def test_form_is_prefilled(self):
        html = self.html(f"/payments/{self.payment_id}/edit")
        self.assertIn('value="500"', html)
        self.assertIn("cannot be changed", html)

    def test_admin_can_correct_amount_date_and_method(self):
        day = (TODAY - timedelta(days=1)).isoformat()
        self.assertEqual(self.edit(amount="450.50", payment_date=day, method="bank_transfer").status_code, 302)
        row = self.conn.execute("SELECT * FROM payments WHERE id = ?", (self.payment_id,)).fetchone()
        self.assertEqual((row["amount"], row["payment_date"], row["method"]), (450.5, day, "bank_transfer"))
        self.assertEqual(row["received_by"], 1)

    def test_correction_may_raise_the_amount_up_to_the_price(self):
        """The payment's own old amount does not count against the balance."""
        self.assertEqual(self.edit(amount="1050").status_code, 302)
        self.assertEqual(self.balance(self.sub_id), 0)
        self.assertIn("more than the remaining balance", self.edit(amount="1050.01").get_data(as_text=True))
        self.assertEqual(self.scalar("SELECT amount FROM payments WHERE id = ?", (self.payment_id,)), 1050)

    def test_correction_cannot_exceed_balance_when_other_payments_exist(self):
        self.pay(self.sub_id, 400)
        self.assertIn("more than the remaining balance", self.edit(amount="700").get_data(as_text=True))   # 700 + 400 > 1050
        self.assertEqual(self.edit(amount="650").status_code, 302)                                             # 650 + 400 = 1050

    def test_subscription_of_a_payment_cannot_be_changed(self):
        other = self.owing()
        self.edit(subscription_id=str(other))
        self.assertEqual(self.scalar("SELECT subscription_id FROM payments WHERE id = ?", (self.payment_id,)), self.sub_id)

    def test_invalid_corrections(self):
        for change, message in (({"amount": "0"}, "greater than zero"), ({"amount": "abc"}, "at most 2 decimals"),
                                ({"payment_date": (TODAY + timedelta(days=1)).isoformat()}, "future"),
                                ({"payment_date": "nope"}, "valid date"), ({"method": "gold"}, "valid payment method")):
            html = self.edit(**change).get_data(as_text=True)
            self.assertIn(message, html)
        self.assertEqual(self.scalar("SELECT amount FROM payments WHERE id = ?", (self.payment_id,)), 500)

    def test_deleting_a_payment_increases_the_balance(self):
        self.assertEqual(self.balance(self.sub_id), 550)
        self.assertIn("data-confirm=", self.html(f"/subscriptions/{self.sub_id}"))
        response = self.post(f"/payments/{self.payment_id}/delete", {"next": f"/subscriptions/{self.sub_id}"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith(f"/subscriptions/{self.sub_id}"))
        self.assertEqual(self.balance(self.sub_id), 1050)

    def test_delete_redirect_ignores_outside_addresses(self):
        for evil in ("https://evil.example.com", "//evil.example.com"):
            self.setUp()
            response = self.post(f"/payments/{self.payment_id}/delete", {"next": evil})
            self.assertNotIn("evil", response.headers["Location"])

    def test_after_deleting_all_payments_the_subscription_can_be_deleted(self):
        self.post(f"/payments/{self.payment_id}/delete")
        response = self.post(f"/subscriptions/{self.sub_id}/delete")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM subscriptions WHERE id = ?", (self.sub_id,)), 0)

    def test_staff_cannot_correct_or_delete(self):
        self.client = self.app.test_client()
        self.login("staff")
        self.assertEqual(self.client.get(f"/payments/{self.payment_id}/edit").status_code, 403)
        self.assertEqual(self.edit(amount="1").status_code, 403)
        self.assertEqual(self.post(f"/payments/{self.payment_id}/delete").status_code, 403)
        self.assertEqual(self.scalar("SELECT amount FROM payments WHERE id = ?", (self.payment_id,)), 500)

    def test_csrf_methods_and_missing_records(self):
        self.assertEqual(self.post(f"/payments/{self.payment_id}/delete", token=False).status_code, 400)
        self.assertEqual(self.client.get(f"/payments/{self.payment_id}/delete").status_code, 405)
        self.assertEqual(self.client.get("/payments/9999/edit").status_code, 404)
        self.assertEqual(self.post("/payments/9999/delete").status_code, 404)
        self.assertEqual(self.post(f"/payments/{self.payment_id}/edit", {"amount": "1", "payment_date": TODAY.isoformat(), "method": "cash"}, token=False).status_code, 400)


class TestWholeWorkflow(PaymentTestCase):
    def test_new_member_to_subscription_to_payment_updates_everything(self):
        """Member -> subscription with part payment -> second payment: lists, dashboard and history agree."""
        revenue_before = self.scalar("SELECT SUM(amount) FROM payments")
        stats_before = self.html("/")
        self.post("/members/new", {"first_name": "Flow", "last_name": "Tester", "phone": "01099990000", "gender": "female", "join_date": TODAY.isoformat()})
        member_id = self.scalar("SELECT id FROM members WHERE phone = '01099990000'")
        self.assertIn("Inactive", self.html(f"/members/{member_id}"))
        response = self.post("/subscriptions/new", {"member_id": str(member_id), "plan_id": "3", "start_date": TODAY.isoformat(),
                                                    "pay_now": "1", "amount": "300", "method": "card"})
        sub_id = int(response.headers["Location"].rsplit("/", 1)[1])
        self.assertIn("Active", self.html(f"/members/{member_id}"))
        self.assertEqual(self.balance(sub_id), 750)
        self.pay(sub_id, 750, method="mobile_wallet")
        self.assertEqual(self.balance(sub_id), 0)
        total_revenue = revenue_before + 1050
        self.assertIn(f"{int(total_revenue):,}", self.html("/"))
        self.assertNotEqual(stats_before, self.html("/"))
        newest = self.html("/payments/?q=Flow")
        self.assertEqual(len(payment_ids(newest)), 2)
        self.assertIn("1,050 EGP", newest)
        detail = self.html(f"/members/{member_id}")
        self.assertIn("1,050 EGP", detail)
        self.assertIn("Card", detail)
        self.assertIn("Mobile wallet", detail)


if __name__ == "__main__":
    unittest.main()
