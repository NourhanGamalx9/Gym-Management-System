"""Membership plans: listing, validation and saving."""
import sqlite3
from datetime import date

from app.db import get_db
from app.services.errors import ServiceError
from app.utils.validators import check_integer, check_money, check_required_text

MAX_DURATION_DAYS = 1095   # 3 years (same limit as the database CHECK)


def list_plans(status="", today=None):
    """Plans with how many subscriptions use them (all time, and valid today)."""
    today = (today or date.today()).isoformat()
    where = {"active": "WHERE p.is_active = 1", "inactive": "WHERE p.is_active = 0"}.get(status, "")
    rows = get_db().execute(
        f"""SELECT p.*,
                   (SELECT COUNT(*) FROM subscriptions s WHERE s.plan_id = p.id) AS total_subscriptions,
                   (SELECT COUNT(*) FROM subscriptions s
                    WHERE s.plan_id = p.id AND s.start_date <= :today AND s.end_date >= :today) AS current_subscriptions
            FROM membership_plans p {where}
            ORDER BY p.is_active DESC, p.duration_days, p.price""", {"today": today}).fetchall()
    return [dict(r) for r in rows]


def get_plan(plan_id):
    """One plan as a dictionary, or None."""
    row = get_db().execute("SELECT * FROM membership_plans WHERE id = ?", (plan_id,)).fetchone()
    return dict(row) if row else None


def validate_plan(form, plan_id=None):
    """Check the plan form. Returns (clean_data, errors)."""
    db = get_db()
    data, errors = {}, {}

    def collect(field, result):
        value, error = result
        if error:
            errors[field] = error
        else:
            data[field] = value

    collect("name", check_required_text(form.get("name"), "Plan name", 50))
    collect("duration_days", check_integer(form.get("duration_days"), "Duration", 1, MAX_DURATION_DAYS))
    collect("price", check_money(form.get("price"), "Price"))
    data["is_active"] = 1 if form.get("is_active") else 0

    # Plan names must be different, ignoring upper/lower case.
    if "name" in data and db.execute("SELECT 1 FROM membership_plans WHERE lower(name) = lower(?) AND id IS NOT ?",
                                     (data["name"], plan_id)).fetchone():
        errors["name"] = "A plan with this name already exists."
    return data, errors


def create_plan(data):
    """Insert a plan and return its id."""
    with get_db() as db:
        return db.execute("INSERT INTO membership_plans (name, duration_days, price, is_active)"
                          " VALUES (:name, :duration_days, :price, :is_active)", data).lastrowid


def update_plan(plan_id, data):
    """Save the edited plan."""
    with get_db() as db:
        db.execute("UPDATE membership_plans SET name = :name, duration_days = :duration_days, price = :price,"
                   " is_active = :is_active WHERE id = :id", {**data, "id": plan_id})


def set_plan_active(plan_id, active):
    """Activate or deactivate a plan."""
    with get_db() as db:
        db.execute("UPDATE membership_plans SET is_active = ? WHERE id = ?", (1 if active else 0, plan_id))


def delete_plan(plan_id):
    """Only a plan that was never sold can be deleted; otherwise deactivate it."""
    db = get_db()
    used = db.execute("SELECT COUNT(*) FROM subscriptions WHERE plan_id = ?", (plan_id,)).fetchone()[0]
    if used:
        raise ServiceError(f"This plan is used by {used} subscription(s) and cannot be deleted. "
                           "Deactivate it instead so it can no longer be sold.")
    try:
        with db:
            db.execute("DELETE FROM membership_plans WHERE id = ?", (plan_id,))
    except sqlite3.IntegrityError:
        raise ServiceError("This plan is linked to other records and cannot be deleted.")
