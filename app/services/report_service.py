"""Reports & Statistics: every number is calculated from the database."""
from datetime import date, timedelta

from app.db import get_db
from app.services.dashboard_service import active_subscriptions_by_plan
from app.services.member_status import MEMBER_STATUS_SQL, expiring_soon_rows, member_status_counts
from app.utils.constants import MEMBER_ACTIVE, MEMBER_EXPIRED, MEMBER_INACTIVE
from app.utils.dates import first_of_month, month_keys, month_label, parse_date, to_date

EXPIRING_CHOICES = (7, 14, 30)       # "expiring within ... days"
LAPSED_CHOICES = (30, 60, 90)        # "lapsed during the last ... days"
RENEWAL_WINDOW_DAYS = 90
NEW_MEMBER_MONTHS = 12
MAX_PERIOD_MONTHS = 120              # a revenue report can cover at most 10 years

PRESETS = ("this_month", "last_month", "last_3_months", "last_12_months", "this_year", "all")
PRESET_LABELS = {"this_month": "This month", "last_month": "Last month", "last_3_months": "Last 3 months",
                 "last_12_months": "Last 12 months", "this_year": "This year", "all": "All time"}
DEFAULT_PRESET = "last_12_months"


def choose(value, allowed, default):
    """Turn a text from the URL into one of the allowed whole numbers (or the default)."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number in allowed else default


# ==========================================================================
# Membership report
# ==========================================================================
def membership_report(today=None, expiring_days=7, lapsed_days=30):
    """Statistics about members and subscriptions as of `today`."""
    today = today or date.today()
    db = get_db()
    params = {"today": today.isoformat()}

    counts = member_status_counts(db, today)
    total = sum(counts.values())
    expiring = expiring_soon_rows(db, today, expiring_days)

    lapsed = [{**dict(r), "days_since": (today - to_date(r["last_end"])).days} for r in db.execute(
        """
        SELECT m.id AS member_id, m.member_code, m.first_name, m.last_name, m.phone, MAX(s.end_date) AS last_end,
               (SELECT p.name FROM subscriptions s2 JOIN membership_plans p ON p.id = s2.plan_id
                WHERE s2.member_id = m.id ORDER BY s2.end_date DESC LIMIT 1) AS plan_name
        FROM members m JOIN subscriptions s ON s.member_id = m.id
        WHERE NOT EXISTS (SELECT 1 FROM subscriptions c WHERE c.member_id = m.id AND c.end_date >= :today)
        GROUP BY m.id
        HAVING MAX(s.end_date) >= :cutoff
        ORDER BY last_end DESC, m.last_name
        """, {"today": params["today"], "cutoff": (today - timedelta(days=lapsed_days)).isoformat()})]

    # Renewal rate: of the subscriptions that ended in the last 90 days, how many were followed
    # by a later subscription of the same member?
    ended, renewed = db.execute(
        """SELECT COUNT(*), COALESCE(SUM(EXISTS (SELECT 1 FROM subscriptions n
                                                 WHERE n.member_id = s.member_id AND n.start_date > s.end_date)), 0)
           FROM subscriptions s WHERE s.end_date >= :from AND s.end_date < :today""",
        {"from": (today - timedelta(days=RENEWAL_WINDOW_DAYS)).isoformat(), "today": params["today"]}).fetchone()

    subscribers, subscriptions = db.execute("SELECT COUNT(DISTINCT member_id), COUNT(*) FROM subscriptions").fetchone()
    month_start = today.replace(day=1).isoformat()

    stats = {
        "total_members": total,
        "active": counts[MEMBER_ACTIVE], "expired": counts[MEMBER_EXPIRED], "never_subscribed": counts[MEMBER_INACTIVE],
        "active_pct": round(100 * counts[MEMBER_ACTIVE] / total, 1) if total else None,
        "expired_pct": round(100 * counts[MEMBER_EXPIRED] / total, 1) if total else None,
        "never_pct": round(100 * counts[MEMBER_INACTIVE] / total, 1) if total else None,
        "expiring_count": len(expiring),
        "lapsed_count": len(lapsed),
        "new_this_month": db.execute("SELECT COUNT(*) FROM members WHERE join_date >= ? AND join_date <= ?",
                                     (month_start, params["today"])).fetchone()[0],
        "renewal_ended": ended, "renewal_renewed": renewed,
        "renewal_rate": round(100 * renewed / ended, 1) if ended else None,
        "avg_subscriptions": round(subscriptions / subscribers, 1) if subscribers else None,
    }

    return {
        "stats": stats, "expiring": expiring, "lapsed": lapsed,
        "expiring_days": expiring_days, "lapsed_days": lapsed_days,
        "charts": {
            "status": {"type": "doughnut", "labels": ["Active", "Expired", "Never subscribed"],
                       "values": [counts[MEMBER_ACTIVE], counts[MEMBER_EXPIRED], counts[MEMBER_INACTIVE]],
                       "colors": ["#16a34a", "#dc2626", "#94a3b8"]},
            "new_members": new_members_per_month(db, today),
            "plans": {**active_subscriptions_by_plan(db, today), "type": "hbar", "label": "Active subscriptions"},
            "trainers": active_members_per_trainer(db, today),
        },
    }


def new_members_per_month(db, today, months=NEW_MEMBER_MONTHS):
    """Members who joined in each of the last 12 months (for a chart)."""
    keys = month_keys(first_of_month(today, months - 1), today)
    found = {r["ym"]: r["n"] for r in db.execute(
        "SELECT substr(join_date, 1, 7) AS ym, COUNT(*) AS n FROM members WHERE substr(join_date, 1, 7) >= ? AND join_date <= ? GROUP BY ym",
        (keys[0], today.isoformat()))}
    return {"type": "bar", "label": "New members", "labels": [month_label(k) for k in keys], "values": [found.get(k, 0) for k in keys]}


def active_members_per_trainer(db, today):
    """Members with a valid subscription, grouped by trainer (for a chart)."""
    rows = db.execute(
        f"""SELECT COALESCE(t.first_name || ' ' || t.last_name, 'No trainer') AS name, COUNT(*) AS n
            FROM (SELECT m.id, m.trainer_id, {MEMBER_STATUS_SQL} AS status FROM members m) x
            LEFT JOIN trainers t ON t.id = x.trainer_id
            WHERE x.status = 'active' GROUP BY x.trainer_id ORDER BY n DESC, name""", {"today": today.isoformat()}).fetchall()
    return {"type": "hbar", "label": "Active members", "labels": [r["name"] for r in rows], "values": [r["n"] for r in rows]}


def membership_csv_rows(status="", today=None):
    """One row per member: contact details, status and when the membership ends / ended."""
    today = today or date.today()
    where = "WHERE status = :status" if status in (MEMBER_ACTIVE, MEMBER_EXPIRED, MEMBER_INACTIVE) else ""
    rows = get_db().execute(
        f"""SELECT * FROM (
                SELECT m.member_code, m.first_name, m.last_name, m.phone, m.email, m.gender, m.join_date,
                       {MEMBER_STATUS_SQL} AS status,
                       (SELECT MAX(end_date) FROM subscriptions s WHERE s.member_id = m.id) AS last_end,
                       t.first_name || ' ' || t.last_name AS trainer
                FROM members m LEFT JOIN trainers t ON t.id = m.trainer_id)
            {where} ORDER BY member_code""", {"today": today.isoformat(), "status": status}).fetchall()
    return [[r["member_code"], r["first_name"], r["last_name"], r["phone"], r["email"] or "", r["gender"], r["join_date"],
             r["status"], r["last_end"] or "", r["trainer"] or ""] for r in rows]


MEMBERSHIP_CSV_HEADER = ["Member ID", "First name", "Last name", "Phone", "Email", "Gender", "Join date", "Status",
                         "Membership end date", "Trainer"]


# ==========================================================================
# Revenue report
# ==========================================================================
def resolve_preset(preset, today, first_payment=None):
    """(date_from, date_to) of a quick period such as 'last_month'."""
    if preset == "this_month":
        return today.replace(day=1), today
    if preset == "last_month":
        first = first_of_month(today, 1)
        return first, today.replace(day=1) - timedelta(days=1)
    if preset == "last_3_months":
        return first_of_month(today, 2), today
    if preset == "this_year":
        return date(today.year, 1, 1), today
    if preset == "all":
        return (first_payment or today), today
    return first_of_month(today, 11), today          # last_12_months (default)


def parse_period(args, today):
    """Work out the report period from the URL. Returns (date_from, date_to, preset, error).

    A bad or impossible request never breaks the page: the error is returned so it can be
    shown, and the default period (last 12 months) is used instead.
    """
    first_payment = get_db().execute("SELECT MIN(payment_date) FROM payments").fetchone()[0]
    first_payment = to_date(first_payment) if first_payment else None
    default = resolve_preset(DEFAULT_PRESET, today)

    preset = args.get("preset", "")
    if preset in PRESETS:
        start, end = resolve_preset(preset, today, first_payment)
        return start, end, preset, None

    text_from, text_to = (args.get("date_from") or "").strip(), (args.get("date_to") or "").strip()
    if not text_from and not text_to:
        return default[0], default[1], DEFAULT_PRESET, None

    start, end = parse_date(text_from), parse_date(text_to)
    error = None
    if start is None or end is None:
        error = "Please enter both dates in the format YYYY-MM-DD."
    elif start > end:
        error = "The start date must be before (or the same as) the end date."
    elif end > today:
        error = "The end date cannot be in the future."
    elif len(month_keys(start, end)) > MAX_PERIOD_MONTHS:
        error = f"The period is too long. Please choose at most {MAX_PERIOD_MONTHS // 12} years."
    if error:
        return default[0], default[1], DEFAULT_PRESET, error
    return start, end, None, None


def revenue_report(date_from, date_to, today=None):
    """Revenue figures for payments dated from `date_from` to `date_to` (both included)."""
    today = today or date.today()
    db = get_db()
    window = {"from": date_from.isoformat(), "to": date_to.isoformat()}

    count, total, average, largest = db.execute(
        "SELECT COUNT(*), COALESCE(SUM(amount), 0), AVG(amount), MAX(amount) FROM payments "
        "WHERE payment_date >= :from AND payment_date <= :to", window).fetchone()

    # Previous period of the same length, right before this one (for the % change).
    length = (date_to - date_from).days + 1
    previous_to = date_from - timedelta(days=1)
    previous_from = previous_to - timedelta(days=length - 1)
    previous_total = db.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM payments WHERE payment_date >= ? AND payment_date <= ?",
        (previous_from.isoformat(), previous_to.isoformat())).fetchone()[0]
    # A percentage is only honest if the previous period is fully covered by recorded payments.
    first_payment = db.execute("SELECT MIN(payment_date) FROM payments").fetchone()[0]
    comparable = first_payment is not None and to_date(first_payment) <= previous_from
    change = round(100 * (total - previous_total) / previous_total, 1) if comparable and previous_total > 0 else None

    # Monthly summary (months without payments are shown as zero).
    keys = month_keys(date_from, date_to)
    per_month = {r["ym"]: r for r in db.execute(
        "SELECT substr(payment_date, 1, 7) AS ym, COUNT(*) AS n, SUM(amount) AS total FROM payments "
        "WHERE payment_date >= :from AND payment_date <= :to GROUP BY ym", window)}
    monthly, previous_revenue = [], None
    for key in keys:
        row = per_month.get(key)
        revenue = round(row["total"], 2) if row else 0
        n = row["n"] if row else 0
        monthly.append({
            "key": key, "label": month_label(key), "payments": n, "revenue": revenue,
            "average": round(revenue / n, 2) if n else None,
            "change": round(100 * (revenue - previous_revenue) / previous_revenue, 1) if previous_revenue else None,
        })
        previous_revenue = revenue
    best = max(monthly, key=lambda m: m["revenue"]) if monthly and total > 0 else None

    by_method = _shares(db.execute(
        "SELECT method AS name, COUNT(*) AS n, SUM(amount) AS total FROM payments "
        "WHERE payment_date >= :from AND payment_date <= :to GROUP BY method ORDER BY total DESC", window), total)
    by_plan = _shares(db.execute(
        """SELECT p.name AS name, COUNT(*) AS n, SUM(pay.amount) AS total
           FROM payments pay JOIN subscriptions s ON s.id = pay.subscription_id JOIN membership_plans p ON p.id = s.plan_id
           WHERE pay.payment_date >= :from AND pay.payment_date <= :to GROUP BY p.id ORDER BY total DESC""", window), total)

    outstanding_rows = [dict(r) for r in db.execute(
        """SELECT s.id, m.id AS member_id, m.member_code, m.first_name, m.last_name, p.name AS plan_name, s.end_date,
                  ROUND(s.price_at_purchase - COALESCE(pay.paid, 0), 2) AS balance
           FROM subscriptions s JOIN members m ON m.id = s.member_id JOIN membership_plans p ON p.id = s.plan_id
           LEFT JOIN (SELECT subscription_id, SUM(amount) AS paid FROM payments GROUP BY subscription_id) pay ON pay.subscription_id = s.id
           WHERE ROUND(s.price_at_purchase - COALESCE(pay.paid, 0), 2) > 0
           ORDER BY balance DESC, s.id""")]

    method_labels = [m["name"].replace("_", " ").capitalize() for m in by_method]
    return {
        "date_from": date_from, "date_to": date_to,
        "stats": {"total": round(total, 2), "count": count, "average": round(average, 2) if average else None,
                  "largest": largest, "previous_total": round(previous_total, 2), "change": change,
                  "previous_from": previous_from, "previous_to": previous_to, "best_month": best,
                  "comparable": comparable, "first_payment": to_date(first_payment) if first_payment else None,
                  "outstanding_total": round(sum(r["balance"] for r in outstanding_rows), 2),
                  "outstanding_count": len(outstanding_rows)},
        "monthly": monthly, "by_method": by_method, "by_plan": by_plan, "outstanding": outstanding_rows[:10],
        "charts": {
            "monthly": {"type": "bar", "label": "Revenue", "money": True, "labels": [m["label"] for m in monthly],
                        "values": [m["revenue"] for m in monthly]},
            "methods": {"type": "doughnut", "money": True, "labels": method_labels,
                        "values": [round(m["total"], 2) for m in by_method]},
            "plans": {"type": "hbar", "label": "Revenue", "money": True, "labels": [p["name"] for p in by_plan],
                      "values": [round(p["total"], 2) for p in by_plan]},
        },
    }


def _shares(rows, grand_total):
    """Rows with their share (%) of the grand total."""
    result = []
    for row in rows:
        total = round(row["total"], 2)
        result.append({"name": row["name"], "payments": row["n"], "total": total,
                       "share": round(100 * total / grand_total, 1) if grand_total else None})
    return result


REVENUE_PAYMENTS_HEADER = ["Date", "Member ID", "First name", "Last name", "Plan", "Subscription start", "Subscription end",
                           "Method", "Amount", "Received by"]
REVENUE_MONTHLY_HEADER = ["Month", "Payments", "Revenue", "Average payment", "Change vs previous month (%)"]


def revenue_payment_rows(date_from, date_to):
    """Every payment of the period, ready for the CSV export."""
    rows = get_db().execute(
        """SELECT pay.payment_date, m.member_code, m.first_name, m.last_name, p.name AS plan_name, s.start_date, s.end_date,
                  pay.method, pay.amount, u.full_name AS received_by
           FROM payments pay JOIN subscriptions s ON s.id = pay.subscription_id JOIN members m ON m.id = s.member_id
           JOIN membership_plans p ON p.id = s.plan_id LEFT JOIN users u ON u.id = pay.received_by
           WHERE pay.payment_date >= ? AND pay.payment_date <= ? ORDER BY pay.payment_date, pay.id""",
        (date_from.isoformat(), date_to.isoformat())).fetchall()
    return [[r["payment_date"], r["member_code"], r["first_name"], r["last_name"], r["plan_name"], r["start_date"], r["end_date"],
             r["method"], r["amount"], r["received_by"] or ""] for r in rows]


def revenue_monthly_rows(report):
    """The monthly summary, ready for the CSV export."""
    return [[m["key"], m["payments"], m["revenue"], m["average"] if m["average"] is not None else "",
             m["change"] if m["change"] is not None else ""] for m in report["monthly"]]
