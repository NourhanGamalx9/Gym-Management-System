"""Date helpers, including the rule that calculates subscription status."""
from datetime import date, datetime, timedelta

from app.utils.constants import (
    DATE_FORMAT,
    EXPIRING_SOON_DAYS,
    STATUS_ACTIVE,
    STATUS_EXPIRED,
    STATUS_EXPIRING_SOON,
    STATUS_UPCOMING,
)


def parse_date(text):
    """Convert 'YYYY-MM-DD' to a date. Returns None if empty or invalid."""
    try:
        return datetime.strptime(text.strip(), DATE_FORMAT).date()
    except (ValueError, AttributeError):
        return None


def to_date(value):
    """Accept a date or an ISO string and always return a date."""
    if isinstance(value, date):
        return value
    return datetime.strptime(value, DATE_FORMAT).date()


def subscription_end_date(start, duration_days):
    """End date of a subscription (inclusive).

    A 30-day plan starting on Jan 1 ends on Jan 30, so the member gets
    exactly 30 days. A renewal starts the day after the previous end date.
    """
    return to_date(start) + timedelta(days=duration_days - 1)


def subscription_status(start_date, end_date, today=None, soon_days=EXPIRING_SOON_DAYS):
    """Calculate a subscription's status from its dates (never stored).

    upcoming       today is before the start date
    expired        today is after the end date
    expiring_soon  active, with `soon_days` days or fewer remaining
    active         everything else inside the date range
    """
    today = to_date(today) if today else date.today()
    start, end = to_date(start_date), to_date(end_date)

    if today < start:
        return STATUS_UPCOMING
    if today > end:
        return STATUS_EXPIRED
    if (end - today).days <= soon_days:
        return STATUS_EXPIRING_SOON
    return STATUS_ACTIVE


def first_of_month(day, months_back=0):
    """First day of the month `months_back` months before `day` (0 = this month)."""
    index = day.year * 12 + (day.month - 1) - months_back
    return date(index // 12, index % 12 + 1, 1)


def month_keys(start, end):
    """['2026-01', '2026-02', ...] for every month from start's month to end's month, oldest first."""
    keys, current, last = [], first_of_month(start), first_of_month(end)
    while current <= last:
        keys.append(current.strftime("%Y-%m"))
        current = first_of_month(current, -1)
    return keys


def month_label(key):
    """'2026-11' -> 'Nov 26'"""
    return date(int(key[:4]), int(key[5:7]), 1).strftime("%b %y")
