"""ONE definition of member status and subscription status in SQL, shared by the
dashboard, the lists and the reports, so they can never disagree.

Status is calculated from the subscriptions table (never stored):
    active    a subscription whose dates cover today
    expired   has had subscriptions, but none covers today
    inactive  never subscribed (or only has a future-dated subscription)

Usage: put MEMBER_STATUS_SQL in a query on  "members m"  and pass
{"today": "YYYY-MM-DD"} as the :today parameter.
"""

from datetime import timedelta

from app.utils.constants import EXPIRING_SOON_DAYS, MEMBER_ACTIVE, MEMBER_EXPIRED, MEMBER_INACTIVE
from app.utils.dates import to_date

MEMBER_STATUS_SQL = """
CASE
    WHEN EXISTS (SELECT 1 FROM subscriptions s
                 WHERE s.member_id = m.id AND s.start_date <= :today AND s.end_date >= :today)
        THEN 'active'
    WHEN EXISTS (SELECT 1 FROM subscriptions s
                 WHERE s.member_id = m.id AND s.end_date < :today)
        THEN 'expired'
    ELSE 'inactive'
END
"""


# Subscription status (same rule as app/utils/dates.py: subscription_status).
# Only needs the :today parameter, and the table to be called "s".
SUBSCRIPTION_STATUS_SQL = f"""
CASE
    WHEN :today < s.start_date THEN 'upcoming'
    WHEN :today > s.end_date THEN 'expired'
    WHEN julianday(s.end_date) - julianday(:today) <= {EXPIRING_SOON_DAYS} THEN 'expiring_soon'
    ELSE 'active'
END
"""


# --------------------------------------------------------------------------
# Shared queries (used by the dashboard AND the reports, so numbers always match)
# --------------------------------------------------------------------------
def member_status_counts(db, today):
    """{'active': n, 'expired': n, 'inactive': n} for all members as of `today` (a date)."""
    counts = {MEMBER_ACTIVE: 0, MEMBER_EXPIRED: 0, MEMBER_INACTIVE: 0}
    rows = db.execute(f"SELECT {MEMBER_STATUS_SQL} AS status, COUNT(*) AS n FROM members m GROUP BY status",
                      {"today": today.isoformat()})
    for row in rows:
        counts[row["status"]] = row["n"]
    return counts


def expiring_soon_rows(db, today, days=EXPIRING_SOON_DAYS):
    """Current subscriptions ending within `days` days that have NOT been renewed.

    "Renewed" = the member has a later subscription (one that starts after this one ends).
    Sorted by end date, so the most urgent come first.
    """
    rows = db.execute(
        """
        SELECT s.id, s.end_date, m.id AS member_id, m.member_code, m.first_name, m.last_name, m.phone,
               p.name AS plan_name,
               ROUND(s.price_at_purchase - COALESCE((SELECT SUM(amount) FROM payments WHERE subscription_id = s.id), 0), 2) AS balance
        FROM subscriptions s
        JOIN members m ON m.id = s.member_id
        JOIN membership_plans p ON p.id = s.plan_id
        WHERE s.start_date <= :today AND s.end_date BETWEEN :today AND :limit
          AND NOT EXISTS (SELECT 1 FROM subscriptions later
                          WHERE later.member_id = s.member_id AND later.start_date > s.end_date)
        ORDER BY s.end_date, m.last_name, m.first_name
        """,
        {"today": today.isoformat(), "limit": (today + timedelta(days=days)).isoformat()},
    ).fetchall()
    return [{**dict(row), "days_left": (to_date(row["end_date"]) - today).days} for row in rows]
