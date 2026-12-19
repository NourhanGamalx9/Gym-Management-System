"""All numbers shown on the dashboard, read from the database."""
from datetime import date

from app.db import get_db
from app.services.member_status import MEMBER_STATUS_SQL, expiring_soon_rows, member_status_counts
from app.utils.constants import (
    MEMBER_ACTIVE,
    MEMBER_EXPIRED,
    MEMBER_INACTIVE,
)
from app.utils.dates import to_date

RECENT_PAYMENTS_LIMIT = 8
RECENT_MEMBERS_LIMIT = 6
EXPIRING_LIST_LIMIT = 6
REVENUE_MONTHS = 12


def get_dashboard_data(today=None):
    """Collect everything the dashboard page needs in one dictionary."""
    today = to_date(today) if today else date.today()
    db = get_db()
    params = {"today": today.isoformat()}

    # --- member counts and expiring subscriptions (shared with the reports) --
    counts = member_status_counts(db, today)
    expiring_rows = expiring_soon_rows(db, today)
    expiring_soon = expiring_rows[:EXPIRING_LIST_LIMIT]

    # --- revenue (money actually received = payments) ------------------------
    total_revenue = db.execute("SELECT COALESCE(SUM(amount), 0) FROM payments").fetchone()[0]
    month_start = today.replace(day=1).isoformat()
    month_revenue = db.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM payments WHERE payment_date >= ? AND payment_date <= ?",
        (month_start, today.isoformat()),
    ).fetchone()[0]

    stats = {
        "total_members": sum(counts.values()),
        "active_members": counts[MEMBER_ACTIVE],
        "inactive_members": counts[MEMBER_EXPIRED] + counts[MEMBER_INACTIVE],
        "expired_members": counts[MEMBER_EXPIRED],
        "never_subscribed": counts[MEMBER_INACTIVE],
        "expiring_soon": len(expiring_rows),
        "total_revenue": total_revenue,
        "month_revenue": month_revenue,
    }

    recent_payments = db.execute(
        """
        SELECT pay.id, pay.amount, pay.payment_date, pay.method,
               m.id AS member_id, m.member_code, m.first_name, m.last_name, p.name AS plan_name
        FROM payments pay
        JOIN subscriptions s ON s.id = pay.subscription_id
        JOIN members m ON m.id = s.member_id
        JOIN membership_plans p ON p.id = s.plan_id
        ORDER BY pay.payment_date DESC, pay.id DESC
        LIMIT ?
        """,
        (RECENT_PAYMENTS_LIMIT,),
    ).fetchall()

    recent_members = db.execute(
        f"""
        SELECT m.id, m.member_code, m.first_name, m.last_name, m.join_date,
               {MEMBER_STATUS_SQL} AS status
        FROM members m
        ORDER BY m.join_date DESC, m.id DESC
        LIMIT ?
        """.replace("LIMIT ?", "LIMIT :limit"),
        {**params, "limit": RECENT_MEMBERS_LIMIT},
    ).fetchall()

    return {
        "stats": stats,
        "expiring_soon": expiring_soon,
        "recent_payments": [dict(r) for r in recent_payments],
        "recent_members": [dict(r) for r in recent_members],
        "charts": {
            "revenue": monthly_revenue(db, today),
            "status": {
                "labels": ["Active", "Expired", "Never subscribed"],
                "values": [counts[MEMBER_ACTIVE], counts[MEMBER_EXPIRED], counts[MEMBER_INACTIVE]],
            },
            "plans": active_subscriptions_by_plan(db, today),
        },
    }


def monthly_revenue(db, today, months=REVENUE_MONTHS):
    """Revenue for each of the last `months` calendar months (0 when no payments)."""
    # Build the list of month keys, oldest first, e.g. ['2025-12', ..., '2026-11'].
    keys = []
    year, month = today.year, today.month
    for _ in range(months):
        keys.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    keys.reverse()

    totals = {
        row["ym"]: row["total"]
        for row in db.execute(
            "SELECT substr(payment_date, 1, 7) AS ym, SUM(amount) AS total FROM payments "
            "WHERE substr(payment_date, 1, 7) >= ? AND payment_date <= ? GROUP BY ym",
            (keys[0], today.isoformat()),
        )
    }
    labels = [date(int(k[:4]), int(k[5:]), 1).strftime("%b %y") for k in keys]
    return {"labels": labels, "values": [round(totals.get(k, 0), 2) for k in keys]}


def active_subscriptions_by_plan(db, today):
    """How many subscriptions valid today each plan has (for a chart)."""
    rows = db.execute(
        """
        SELECT p.name, COUNT(*) AS n
        FROM subscriptions s JOIN membership_plans p ON p.id = s.plan_id
        WHERE s.start_date <= :today AND s.end_date >= :today
        GROUP BY p.id ORDER BY n DESC, p.name
        """,
        {"today": today.isoformat()},
    ).fetchall()
    return {"labels": [r["name"] for r in rows], "values": [r["n"] for r in rows]}
