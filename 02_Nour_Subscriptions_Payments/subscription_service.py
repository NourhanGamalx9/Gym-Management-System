"""Subscriptions: listing, creating (also used for renewing) and deleting."""
from datetime import date, timedelta

from app.db import get_db, write_transaction
from app.services.errors import ServiceError
from app.services.member_status import SUBSCRIPTION_STATUS_SQL
from app.utils.constants import PAYMENT_METHODS, STATUS_ACTIVE, STATUS_EXPIRED, STATUS_EXPIRING_SOON, STATUS_UPCOMING
from app.utils.dates import subscription_end_date, subscription_status, to_date
from app.utils.pagination import paginate
from app.utils.search import member_search_condition
from app.utils.validators import check_choice, check_date, check_money, parse_id

PER_PAGE = 15
MAX_ADVANCE_DAYS = 365          # a subscription may start at most one year ahead
STATUS_FILTERS = ("active", STATUS_EXPIRING_SOON, STATUS_UPCOMING, STATUS_EXPIRED)  # "active" = valid today
PAYMENT_FILTERS = ("unpaid", "paid")

# Money paid so far for each subscription (joined into list queries).
PAID_JOIN = "LEFT JOIN (SELECT subscription_id, SUM(amount) AS paid FROM payments GROUP BY subscription_id) pay ON pay.subscription_id = s.id"


# --------------------------------------------------------------------------
# Listing
# --------------------------------------------------------------------------
def search_subscriptions(query="", status="", plan="", payment="", page=1, today=None):
    """Subscriptions matching the search text and filters, one page at a time.

    status   active (valid today, includes expiring soon) / expiring_soon / upcoming / expired
    plan     a plan id
    payment  unpaid (balance left to pay) / paid (fully paid)
    """
    today = (today or date.today()).isoformat()
    params = {"today": today}
    member_condition = member_search_condition(query.strip(), params, "m.") if (query or "").strip() else None
    conditions = []   # conditions on the calculated columns (status, balance, ...)

    if status == "active":
        conditions.append("status IN ('active', 'expiring_soon')")
    elif status in STATUS_FILTERS:
        conditions.append("status = :status")
        params["status"] = status
    if parse_id(plan) is not None:
        conditions.append("plan_id = :plan")
        params["plan"] = parse_id(plan)
    if payment == "unpaid":
        conditions.append("balance > 0")
    elif payment == "paid":
        conditions.append("balance <= 0")

    # The member search refers to the "m." alias, so it goes inside the inner query;
    # the other conditions use calculated columns, so they go outside it.
    inner = f"""
        SELECT s.*, m.member_code, m.first_name, m.last_name, m.phone, p.name AS plan_name,
               COALESCE(pay.paid, 0) AS paid,
               ROUND(s.price_at_purchase - COALESCE(pay.paid, 0), 2) AS balance,
               {SUBSCRIPTION_STATUS_SQL} AS status,
               NOT EXISTS (SELECT 1 FROM subscriptions later
                           WHERE later.member_id = s.member_id AND later.end_date > s.end_date) AS is_latest
        FROM subscriptions s
        JOIN members m ON m.id = s.member_id
        JOIN membership_plans p ON p.id = s.plan_id
        {PAID_JOIN}
    """
    if member_condition:
        inner += " WHERE " + member_condition
    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    db = get_db()
    total = db.execute(f"SELECT COUNT(*) FROM ({inner}) {where}", params).fetchone()[0]
    pagination = paginate(total, page, PER_PAGE)
    rows = db.execute(
        f"SELECT * FROM ({inner}) {where} ORDER BY start_date DESC, id DESC LIMIT :limit OFFSET :offset",
        {**params, "limit": PER_PAGE, "offset": pagination["offset"]},
    ).fetchall()
    return {"subscriptions": [dict(r) for r in rows], "pagination": pagination}


def status_counts(today=None):
    """How many subscriptions are in each state (for the summary chips above the list)."""
    today = (today or date.today()).isoformat()
    counts = {STATUS_ACTIVE: 0, STATUS_EXPIRING_SOON: 0, STATUS_UPCOMING: 0, STATUS_EXPIRED: 0}
    rows = get_db().execute(
        f"SELECT {SUBSCRIPTION_STATUS_SQL} AS status, COUNT(*) AS n FROM subscriptions s GROUP BY status", {"today": today})
    for row in rows:
        counts[row["status"]] = row["n"]
    counts["valid_now"] = counts[STATUS_ACTIVE] + counts[STATUS_EXPIRING_SOON]
    return counts


# --------------------------------------------------------------------------
# One subscription
# --------------------------------------------------------------------------
def get_subscription(subscription_id):
    """One subscription row, or None."""
    row = get_db().execute("SELECT * FROM subscriptions WHERE id = ?", (subscription_id,)).fetchone()
    return dict(row) if row else None


def get_subscription_detail(subscription_id, today=None):
    """A subscription with its member, plan, balance, status and payments."""
    today = today or date.today()
    db = get_db()
    row = db.execute(
        """SELECT s.*, m.member_code, m.first_name, m.last_name, m.phone, p.name AS plan_name,
                  p.duration_days, u.full_name AS created_by_name,
                  COALESCE((SELECT SUM(amount) FROM payments WHERE subscription_id = s.id), 0) AS paid
           FROM subscriptions s
           JOIN members m ON m.id = s.member_id
           JOIN membership_plans p ON p.id = s.plan_id
           LEFT JOIN users u ON u.id = s.created_by
           WHERE s.id = ?""", (subscription_id,)).fetchone()
    if row is None:
        return None
    sub = dict(row)
    sub["status"] = subscription_status(sub["start_date"], sub["end_date"], today)
    sub["balance"] = round(sub["price_at_purchase"] - sub["paid"], 2)
    sub["days_left"] = (to_date(sub["end_date"]) - today).days
    sub["is_latest"] = not db.execute(
        "SELECT 1 FROM subscriptions WHERE member_id = ? AND end_date > ?", (sub["member_id"], sub["end_date"])).fetchone()
    sub["payments"] = [dict(r) for r in db.execute(
        """SELECT pay.*, u.full_name AS received_by_name FROM payments pay
           LEFT JOIN users u ON u.id = pay.received_by
           WHERE pay.subscription_id = ? ORDER BY pay.payment_date DESC, pay.id DESC""", (subscription_id,))]
    return sub


# --------------------------------------------------------------------------
# Choices for the form
# --------------------------------------------------------------------------
def member_choices():
    """(id, label) for every member, e.g. (3, 'GYM-0003 - Ziad Ibrahim (01578794326)')."""
    rows = get_db().execute("SELECT id, member_code, first_name, last_name, phone FROM members ORDER BY member_code")
    return [(r["id"], f"{r['member_code']} - {r['first_name']} {r['last_name']} ({r['phone']})") for r in rows]


def plan_choices():
    """Active plans with the details the form needs to show the end date and price."""
    return [dict(r) for r in get_db().execute(
        "SELECT id, name, duration_days, price FROM membership_plans WHERE is_active = 1 ORDER BY duration_days, price")]


def renewal_defaults(subscription_id, today=None):
    """Pre-filled form values for renewing: same member and plan, starting right after
    the member's last subscription ends (or today if that already ended)."""
    today = today or date.today()
    sub = get_subscription(subscription_id)
    if sub is None:
        return None
    db = get_db()
    last_end = to_date(db.execute("SELECT MAX(end_date) FROM subscriptions WHERE member_id = ?", (sub["member_id"],)).fetchone()[0])
    start = max(last_end + timedelta(days=1), today)
    plan = db.execute("SELECT id FROM membership_plans WHERE id = ? AND is_active = 1", (sub["plan_id"],)).fetchone()
    return {"member_id": str(sub["member_id"]), "plan_id": str(plan["id"]) if plan else "",
            "start_date": start.isoformat(), "pay_now": "1", "method": PAYMENT_METHODS[0]}


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------
def find_overlap(db, member_id, start_date, end_date):
    """An existing subscription of this member that shares days with [start, end], if any."""
    return db.execute(
        """SELECT s.start_date, s.end_date, p.name AS plan_name FROM subscriptions s
           JOIN membership_plans p ON p.id = s.plan_id
           WHERE s.member_id = ? AND s.start_date <= ? AND s.end_date >= ?
           ORDER BY s.start_date LIMIT 1""", (member_id, end_date, start_date)).fetchone()


def validate_subscription(form, today=None):
    """Check the form. Returns (data, errors). data holds the derived end date and price."""
    from app.utils.formatting import fmt_date, money
    today = today or date.today()
    db = get_db()
    data, errors = {}, {}

    member = None
    if parse_id(form.get("member_id")) is not None:
        member = db.execute("SELECT id, join_date FROM members WHERE id = ?", (parse_id(form.get("member_id")),)).fetchone()
    if member is None:
        errors["member_id"] = "Please choose a member from the list."
    else:
        data["member_id"] = member["id"]

    plan = None
    if parse_id(form.get("plan_id")) is not None:
        plan = db.execute("SELECT * FROM membership_plans WHERE id = ?", (parse_id(form.get("plan_id")),)).fetchone()
    if plan is None:
        errors["plan_id"] = "Please choose a plan from the list."
    elif not plan["is_active"]:
        errors["plan_id"] = "This plan is not active, so it cannot be sold."
    else:
        data["plan_id"] = plan["id"]
        data["price"] = plan["price"]

    start, error = check_date(form.get("start_date"), "Start date", allow_future=True, today=today)
    if error:
        errors["start_date"] = error
    elif to_date(start) > today + timedelta(days=MAX_ADVANCE_DAYS):
        errors["start_date"] = f"The start date cannot be more than {MAX_ADVANCE_DAYS} days ahead."
    elif member is not None and start < member["join_date"]:
        errors["start_date"] = f"The start date cannot be before the member joined ({fmt_date(member['join_date'])})."
    else:
        data["start_date"] = start

    if {"member_id", "plan_id", "start_date"} <= set(data):
        data["end_date"] = subscription_end_date(data["start_date"], plan["duration_days"]).isoformat()
        clash = find_overlap(db, data["member_id"], data["start_date"], data["end_date"])
        if clash:
            errors["start_date"] = (f"This member already has a {clash['plan_name']} subscription from {fmt_date(clash['start_date'])} "
                                    f"to {fmt_date(clash['end_date'])} that overlaps these dates. "
                                    "To continue the membership, start the new one after it ends.")

    # Optional payment taken at the same time.
    data["payment"] = None
    if form.get("pay_now"):
        amount, error = check_money(form.get("amount"), "Payment amount")
        if error:
            errors["amount"] = error
        elif "price" in data and amount > data["price"] + 0.001:
            errors["amount"] = f"The payment cannot be more than the plan price ({money(data['price'])})."
        method, method_error = check_choice(form.get("method"), "Payment method", PAYMENT_METHODS)
        if method_error:
            errors["method"] = method_error
        if not error and not method_error and "amount" not in errors:
            data["payment"] = {"amount": amount, "method": method}
    return data, errors


# --------------------------------------------------------------------------
# Saving
# --------------------------------------------------------------------------
def create_subscription(data, user_id, today=None):
    """Create the subscription (and its first payment, if any) as one all-or-nothing step.

    Price and end date are taken from the plan in the database again, inside the
    locked transaction, so nothing sent by the browser can change them.
    """
    today = today or date.today()
    db = get_db()
    with write_transaction(db):
        plan = db.execute("SELECT * FROM membership_plans WHERE id = ? AND is_active = 1", (data["plan_id"],)).fetchone()
        if plan is None:
            raise ServiceError("This plan is no longer available.")
        end_date = subscription_end_date(data["start_date"], plan["duration_days"]).isoformat()
        if find_overlap(db, data["member_id"], data["start_date"], end_date):
            raise ServiceError("This member already has a subscription that overlaps these dates.")
        cursor = db.execute(
            "INSERT INTO subscriptions (member_id, plan_id, start_date, end_date, price_at_purchase, created_by)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (data["member_id"], plan["id"], data["start_date"], end_date, plan["price"], user_id))
        subscription_id = cursor.lastrowid
        payment = data.get("payment")
        if payment:
            if payment["amount"] > plan["price"] + 0.001:
                raise ServiceError("The payment cannot be more than the plan price.")
            db.execute(
                "INSERT INTO payments (subscription_id, amount, payment_date, method, received_by) VALUES (?, ?, ?, ?, ?)",
                (subscription_id, payment["amount"], today.isoformat(), payment["method"], user_id))
    return subscription_id


def delete_subscription(subscription_id):
    """Delete a subscription that has no payments. Delete its payments first if it was a mistake."""
    db = get_db()
    count = db.execute("SELECT COUNT(*) FROM payments WHERE subscription_id = ?", (subscription_id,)).fetchone()[0]
    if count:
        raise ServiceError(f"This subscription has {count} payment(s) recorded, so it cannot be deleted. "
                           "Delete its payments first if it was entered by mistake.")
    with write_transaction(db):
        db.execute("DELETE FROM subscriptions WHERE id = ?", (subscription_id,))
