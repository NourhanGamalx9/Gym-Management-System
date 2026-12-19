"""Payments: listing, recording, correcting and deleting.

Rule that protects the money figures: the payments of a subscription can never
add up to more than the price that was charged for it.
"""
import sqlite3
from datetime import date

from app.db import get_db, write_transaction
from app.services.errors import ServiceError
from app.utils.constants import PAYMENT_METHODS
from app.utils.dates import parse_date
from app.utils.formatting import fmt_date, money
from app.utils.pagination import paginate
from app.utils.search import member_search_condition
from app.utils.validators import check_choice, check_date, check_money, parse_id

PER_PAGE = 15


# --------------------------------------------------------------------------
# Listing
# --------------------------------------------------------------------------
def search_payments(query="", method="", date_from="", date_to="", page=1):
    """Payments matching the search text and filters (newest first), plus the total of ALL matches."""
    params, conditions = {}, []
    if query:
        conditions.append(member_search_condition(query.strip(), params, "m."))
    if method in PAYMENT_METHODS:
        conditions.append("pay.method = :method")
        params["method"] = method
    if parse_date(date_from):
        conditions.append("pay.payment_date >= :date_from")
        params["date_from"] = date_from.strip()
    if parse_date(date_to):
        conditions.append("pay.payment_date <= :date_to")
        params["date_to"] = date_to.strip()
    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    base = f"""
        FROM payments pay
        JOIN subscriptions s ON s.id = pay.subscription_id
        JOIN members m ON m.id = s.member_id
        JOIN membership_plans p ON p.id = s.plan_id
        LEFT JOIN users u ON u.id = pay.received_by
        {where}
    """
    db = get_db()
    count, total_amount = db.execute(f"SELECT COUNT(*), COALESCE(SUM(pay.amount), 0) {base}", params).fetchone()
    pagination = paginate(count, page, PER_PAGE)
    rows = db.execute(
        f"""SELECT pay.*, s.start_date, s.end_date, m.id AS member_id, m.member_code, m.first_name, m.last_name,
                   p.name AS plan_name, u.full_name AS received_by_name
            {base} ORDER BY pay.payment_date DESC, pay.id DESC LIMIT :limit OFFSET :offset""",
        {**params, "limit": PER_PAGE, "offset": pagination["offset"]}).fetchall()
    return {"payments": [dict(r) for r in rows], "pagination": pagination, "total_amount": total_amount}


def get_payment(payment_id):
    """One payment with its member and plan, or None."""
    row = get_db().execute(
        """SELECT pay.*, s.member_id, s.price_at_purchase, s.start_date, s.end_date, m.first_name, m.last_name,
                  m.member_code, p.name AS plan_name
           FROM payments pay JOIN subscriptions s ON s.id = pay.subscription_id
           JOIN members m ON m.id = s.member_id JOIN membership_plans p ON p.id = s.plan_id
           WHERE pay.id = ?""", (payment_id,)).fetchone()
    return dict(row) if row else None


# --------------------------------------------------------------------------
# Balance
# --------------------------------------------------------------------------
def subscription_balance(db, subscription_id, exclude_payment_id=None):
    """(price, paid, balance) of a subscription. Pass exclude_payment_id when correcting a payment."""
    row = db.execute(
        """SELECT s.price_at_purchase AS price,
                  COALESCE((SELECT SUM(amount) FROM payments WHERE subscription_id = s.id AND id IS NOT ?), 0) AS paid
           FROM subscriptions s WHERE s.id = ?""", (exclude_payment_id, subscription_id)).fetchone()
    if row is None:
        return None
    return row["price"], round(row["paid"], 2), round(row["price"] - row["paid"], 2)


def payable_subscriptions(today=None):
    """Subscriptions that still have something to pay, for the 'record payment' drop-down."""
    rows = get_db().execute(
        """SELECT s.id, s.start_date, s.end_date, m.member_code, m.first_name, m.last_name, p.name AS plan_name,
                  ROUND(s.price_at_purchase - COALESCE(pay.paid, 0), 2) AS balance
           FROM subscriptions s
           JOIN members m ON m.id = s.member_id JOIN membership_plans p ON p.id = s.plan_id
           LEFT JOIN (SELECT subscription_id, SUM(amount) AS paid FROM payments GROUP BY subscription_id) pay
                  ON pay.subscription_id = s.id
           WHERE ROUND(s.price_at_purchase - COALESCE(pay.paid, 0), 2) > 0
           ORDER BY s.start_date DESC, s.id DESC""").fetchall()
    return [dict(r) for r in rows]


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------
def validate_payment(form, payment_id=None, subscription_id=None, today=None):
    """Check the form. Returns (data, errors).

    When correcting an existing payment (payment_id given) the subscription is fixed.
    """
    today = today or date.today()
    db = get_db()
    data, errors = {}, {}

    if payment_id is not None:
        existing = get_payment(payment_id)
        subscription_id = existing["subscription_id"]
    wanted = parse_id(str(subscription_id)) if subscription_id is not None else parse_id(form.get("subscription_id"))
    subscription = None
    if wanted is not None:
        subscription = db.execute(
            "SELECT s.id, s.price_at_purchase, m.join_date FROM subscriptions s JOIN members m ON m.id = s.member_id WHERE s.id = ?",
            (wanted,)).fetchone()
    if subscription is None:
        errors["subscription_id"] = "Please choose a subscription from the list."
    else:
        data["subscription_id"] = subscription["id"]

    amount, error = check_money(form.get("amount"), "Amount")
    if error:
        errors["amount"] = error
    elif subscription is not None:
        _, paid, balance = subscription_balance(db, subscription["id"], exclude_payment_id=payment_id)
        if amount > balance + 0.001:
            errors["amount"] = (f"This is more than the remaining balance. The subscription costs {money(subscription['price_at_purchase'])}, "
                                f"{money(paid)} is already paid, so at most {money(balance)} can be recorded.")
        else:
            data["amount"] = amount

    pay_date, error = check_date(form.get("payment_date"), "Payment date", today=today)
    if error:
        errors["payment_date"] = error
    elif subscription is not None and pay_date < subscription["join_date"]:
        errors["payment_date"] = f"The payment date cannot be before the member joined ({fmt_date(subscription['join_date'])})."
    else:
        data["payment_date"] = pay_date

    method, error = check_choice(form.get("method"), "Payment method", PAYMENT_METHODS)
    if error:
        errors["method"] = error
    else:
        data["method"] = method
    return data, errors


# --------------------------------------------------------------------------
# Saving
# --------------------------------------------------------------------------
def _check_balance_again(db, data, payment_id=None):
    """Repeat the balance check inside the locked transaction (two clicks / two people at once)."""
    balance = subscription_balance(db, data["subscription_id"], exclude_payment_id=payment_id)
    if balance is None:
        raise ServiceError("This subscription no longer exists.")
    if data["amount"] > balance[2] + 0.001:
        raise ServiceError(f"The payment was not saved: at most {money(balance[2])} can still be recorded for this subscription.")


def record_payment(data, user_id):
    """Save a new payment (balance re-checked inside a locked transaction)."""
    db = get_db()
    with write_transaction(db):
        _check_balance_again(db, data)
        return db.execute(
            "INSERT INTO payments (subscription_id, amount, payment_date, method, received_by) VALUES (?, ?, ?, ?, ?)",
            (data["subscription_id"], data["amount"], data["payment_date"], data["method"], user_id)).lastrowid


def update_payment(payment_id, data):
    """Save a corrected payment (balance re-checked, ignoring its own old amount)."""
    db = get_db()
    with write_transaction(db):
        _check_balance_again(db, data, payment_id)
        db.execute("UPDATE payments SET amount = ?, payment_date = ?, method = ? WHERE id = ?",
                   (data["amount"], data["payment_date"], data["method"], payment_id))


def delete_payment(payment_id):
    """Delete a payment."""
    try:
        with write_transaction(get_db()) as db:
            db.execute("DELETE FROM payments WHERE id = ?", (payment_id,))
    except sqlite3.IntegrityError:
        raise ServiceError("This payment is linked to other records and cannot be deleted.")
