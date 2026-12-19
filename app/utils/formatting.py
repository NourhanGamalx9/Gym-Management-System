"""Display helpers used in templates (registered as Jinja filters)."""
from datetime import date, datetime

from app.utils.constants import CURRENCY, DATE_FORMAT


def money(value):
    """72475 -> '72,475 EGP'   |   1234.5 -> '1,234.50 EGP'"""
    value = round(float(value or 0), 2)
    text = f"{value:,.0f}" if value == int(value) else f"{value:,.2f}"
    return f"{text} {CURRENCY}"


def amount(value):
    """72475 -> '72,475'  (no currency: the label says which currency it is)"""
    value = round(float(value or 0), 2)
    return f"{value:,.0f}" if value == int(value) else f"{value:,.2f}"


def number(value):
    """1234 -> '1,234'"""
    return f"{int(value or 0):,}"


def fmt_date(value):
    """'2026-11-28' (or a date) -> '28 Nov 2026'. Empty values give a dash."""
    if not value:
        return "-"
    if not isinstance(value, date):
        value = datetime.strptime(value, DATE_FORMAT).date()
    return f"{value.day} {value.strftime('%b %Y')}"


def label(value):
    """'bank_transfer' -> 'Bank transfer'"""
    return (value or "").replace("_", " ").capitalize()


def initials(full_name):
    """'Gym Administrator' -> 'GA'"""
    parts = (full_name or "").split()
    return "".join(part[0] for part in parts[:2]).upper() or "?"


def duration_text(days):
    """30 -> '30 days (1 month)', 365 -> '365 days (1 year)', 45 -> '45 days'"""
    days = int(days)
    if days % 365 == 0:
        count, unit = days // 365, "year"
    elif days % 30 == 0:
        count, unit = days // 30, "month"
    else:
        return f"{days} days"
    return f"{days} days ({count} {unit}{'s' if count != 1 else ''})"


def days_left_text(days):
    """0 -> 'Today', 1 -> 'Tomorrow', 5 -> 'In 5 days'"""
    if days <= 0:
        return "Today"
    if days == 1:
        return "Tomorrow"
    return f"In {days} days"


def percent(value, decimals=1):
    """12.345 -> '12.3%'. None gives a dash."""
    return "-" if value is None else f"{value:.{decimals}f}%"


def change_text(value):
    """Change between two periods: 12.5 -> '+12.5%', -3 -> '-3.0%', None -> '-'."""
    if value is None:
        return "-"
    return f"{value:+.1f}%"


def register_filters(app):
    """Make the display helpers available in templates as filters."""
    for function in (money, amount, number, fmt_date, label, initials, duration_text, days_left_text, percent, change_text):
        app.jinja_env.filters[function.__name__] = function
