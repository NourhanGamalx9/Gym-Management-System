"""Trainers: searching, validation and saving."""
import sqlite3
from datetime import date

from app.db import get_db
from app.services.errors import ServiceError
from app.services.member_status import MEMBER_STATUS_SQL
from app.utils.search import like_pattern
from app.utils.validators import (
    check_date, check_optional_email, check_person_name, check_phone, check_required_text,
)

STATUS_FILTERS = ("active", "inactive")


def search_trainers(query="", status=""):
    """Trainers with their number of assigned members."""
    query = (query or "").strip()
    conditions, params = [], {}
    if query:
        params["like"] = like_pattern(query)
        conditions.append("(t.first_name || ' ' || t.last_name LIKE :like ESCAPE '\\' "
                          "OR t.phone LIKE :like ESCAPE '\\' OR t.specialization LIKE :like ESCAPE '\\')")
    if status == "active":
        conditions.append("t.is_active = 1")
    elif status == "inactive":
        conditions.append("t.is_active = 0")
    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    rows = get_db().execute(
        f"""SELECT t.*, (SELECT COUNT(*) FROM members m WHERE m.trainer_id = t.id) AS member_count
            FROM trainers t {where} ORDER BY t.is_active DESC, t.first_name, t.last_name""", params).fetchall()
    return [dict(r) for r in rows]


def get_trainer(trainer_id):
    """One trainer as a dictionary, or None."""
    row = get_db().execute("SELECT * FROM trainers WHERE id = ?", (trainer_id,)).fetchone()
    return dict(row) if row else None


def get_trainer_detail(trainer_id, today=None):
    """Trainer with the members assigned to them."""
    trainer = get_trainer(trainer_id)
    if trainer is None:
        return None
    today = (today or date.today()).isoformat()
    rows = get_db().execute(
        f"""SELECT m.id, m.member_code, m.first_name, m.last_name, m.phone, {MEMBER_STATUS_SQL} AS status
            FROM members m WHERE m.trainer_id = :id ORDER BY m.first_name, m.last_name""",
        {"id": trainer_id, "today": today}).fetchall()
    trainer["members"] = [dict(r) for r in rows]
    return trainer


def validate_trainer(form, trainer_id=None, today=None):
    """Check the trainer form. Returns (clean_data, errors)."""
    db = get_db()
    data, errors = {}, {}

    def collect(field, result):
        value, error = result
        if error:
            errors[field] = error
        else:
            data[field] = value

    collect("first_name", check_person_name(form.get("first_name"), "First name"))
    collect("last_name", check_person_name(form.get("last_name"), "Last name"))
    collect("phone", check_phone(form.get("phone")))
    collect("email", check_optional_email(form.get("email")))
    collect("specialization", check_required_text(form.get("specialization"), "Specialization", 60))
    collect("hire_date", check_date(form.get("hire_date"), "Hire date", today=today))
    data["is_active"] = 1 if form.get("is_active") else 0

    if "phone" in data and db.execute("SELECT 1 FROM trainers WHERE phone = ? AND id IS NOT ?",
                                      (data["phone"], trainer_id)).fetchone():
        errors["phone"] = "Another trainer already has this phone number."
    if data.get("email") and db.execute("SELECT 1 FROM trainers WHERE email = ? AND id IS NOT ?",
                                        (data["email"], trainer_id)).fetchone():
        errors["email"] = "Another trainer already has this email."
    return data, errors


def create_trainer(data):
    """Insert a trainer and return the new id."""
    with get_db() as db:
        return db.execute(
            "INSERT INTO trainers (first_name, last_name, phone, email, specialization, hire_date, is_active)"
            " VALUES (:first_name, :last_name, :phone, :email, :specialization, :hire_date, :is_active)", data).lastrowid


def update_trainer(trainer_id, data):
    """Save the edited trainer."""
    with get_db() as db:
        db.execute(
            "UPDATE trainers SET first_name = :first_name, last_name = :last_name, phone = :phone, email = :email,"
            " specialization = :specialization, hire_date = :hire_date, is_active = :is_active WHERE id = :id",
            {**data, "id": trainer_id})


def count_assigned_members(trainer_id):
    """How many members have this trainer."""
    return get_db().execute("SELECT COUNT(*) FROM members WHERE trainer_id = ?", (trainer_id,)).fetchone()[0]


def delete_trainer(trainer_id):
    """Delete a trainer. Their members are kept and become 'no trainer' (ON DELETE SET NULL).
    Returns how many members were unassigned."""
    assigned = count_assigned_members(trainer_id)
    try:
        with get_db() as db:
            db.execute("DELETE FROM trainers WHERE id = ?", (trainer_id,))
    except sqlite3.IntegrityError:
        raise ServiceError("This trainer is linked to other records and cannot be deleted.")
    return assigned
