"""Members: searching, validation and saving."""
import sqlite3
from datetime import date

from app.db import get_db
from app.services.errors import ServiceError
from app.services.member_status import MEMBER_STATUS_SQL
from app.utils.constants import GENDERS, MEMBER_ACTIVE, MEMBER_EXPIRED, MEMBER_INACTIVE
from app.utils.dates import subscription_status
from app.utils.formatting import fmt_date
from app.utils.pagination import paginate
from app.utils.search import member_search_condition
from app.utils.validators import (
    parse_id, check_birth_date, check_choice, check_date, check_optional_email, check_optional_text,
    check_person_name, check_phone,
)

PER_PAGE = 15
STATUS_FILTERS = (MEMBER_ACTIVE, MEMBER_EXPIRED, MEMBER_INACTIVE)
MEMBER_CODE_PREFIX = "GYM-"


# --------------------------------------------------------------------------
# Searching and filtering
# --------------------------------------------------------------------------
def search_members(query="", status="", trainer="", page=1, today=None):
    """Members matching the search text and filters, one page at a time.

    query    part of first name, last name, full name, phone number or member ID
    status   active / expired / inactive (calculated from subscriptions)
    trainer  a trainer id, or "none" for members without a trainer
    """
    today = (today or date.today()).isoformat()
    query = (query or "").strip()
    conditions, params = [], {"today": today}

    if query:
        conditions.append(member_search_condition(query, params))
    if status in STATUS_FILTERS:
        conditions.append("status = :status")
        params["status"] = status
    if trainer == "none":
        conditions.append("trainer_id IS NULL")
    elif parse_id(trainer) is not None:
        conditions.append("trainer_id = :trainer")
        params["trainer"] = parse_id(trainer)

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    base = f"""
        SELECT m.*, t.first_name || ' ' || t.last_name AS trainer_name,
               {MEMBER_STATUS_SQL} AS status,
               (SELECT MAX(s.end_date) FROM subscriptions s WHERE s.member_id = m.id) AS last_end
        FROM members m LEFT JOIN trainers t ON t.id = m.trainer_id
    """
    db = get_db()
    total = db.execute(f"SELECT COUNT(*) FROM ({base}) {where}", params).fetchone()[0]
    pagination = paginate(total, page, PER_PAGE)
    rows = db.execute(
        f"SELECT * FROM ({base}) {where} ORDER BY member_code LIMIT :limit OFFSET :offset",
        {**params, "limit": PER_PAGE, "offset": pagination["offset"]},
    ).fetchall()
    return {"members": [dict(r) for r in rows], "pagination": pagination}


# --------------------------------------------------------------------------
# Reading one member
# --------------------------------------------------------------------------
def get_member(member_id):
    """One member as a dictionary, or None."""
    row = get_db().execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
    return dict(row) if row else None


def get_member_detail(member_id, today=None):
    """Member profile with status, trainer, subscriptions and payments."""
    today = today or date.today()
    db = get_db()
    row = db.execute(
        f"""SELECT m.*, t.first_name || ' ' || t.last_name AS trainer_name,
                   {MEMBER_STATUS_SQL} AS status
            FROM members m LEFT JOIN trainers t ON t.id = m.trainer_id WHERE m.id = :id""",
        {"id": member_id, "today": today.isoformat()},
    ).fetchone()
    if row is None:
        return None
    member = dict(row)

    subscriptions = []
    for sub in db.execute(
        """SELECT s.*, p.name AS plan_name,
                  COALESCE((SELECT SUM(amount) FROM payments WHERE subscription_id = s.id), 0) AS paid
           FROM subscriptions s JOIN membership_plans p ON p.id = s.plan_id
           WHERE s.member_id = ? ORDER BY s.start_date DESC, s.id DESC""", (member_id,)):
        item = dict(sub)
        item["status"] = subscription_status(item["start_date"], item["end_date"], today)
        item["balance"] = round(item["price_at_purchase"] - item["paid"], 2)
        subscriptions.append(item)

    payments = [dict(p) for p in db.execute(
        """SELECT pay.*, p.name AS plan_name, u.full_name AS received_by_name
           FROM payments pay
           JOIN subscriptions s ON s.id = pay.subscription_id
           JOIN membership_plans p ON p.id = s.plan_id
           LEFT JOIN users u ON u.id = pay.received_by
           WHERE s.member_id = ? ORDER BY pay.payment_date DESC, pay.id DESC""", (member_id,))]

    member["subscriptions"] = subscriptions
    member["payments"] = payments
    member["total_paid"] = sum(p["amount"] for p in payments)
    member["age"] = _age(member["date_of_birth"], today)
    return member


def _age(date_of_birth, today):
    if not date_of_birth:
        return None
    born = date.fromisoformat(date_of_birth)
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def trainer_choices(current_trainer_id=None):
    """(id, name) pairs for the trainer drop-down: active trainers, plus the member's current one."""
    rows = get_db().execute(
        "SELECT id, first_name || ' ' || last_name AS name FROM trainers "
        "WHERE is_active = 1 OR id = ? ORDER BY first_name, last_name", (current_trainer_id,))
    return [(row["id"], row["name"]) for row in rows]


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------
def validate_member(form, member_id=None, today=None):
    """Check the submitted form. Returns (clean_data, errors); errors is {field: message}."""
    today = today or date.today()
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
    collect("gender", check_choice(form.get("gender"), "Gender", GENDERS))
    collect("date_of_birth", check_birth_date(form.get("date_of_birth"), today))
    collect("join_date", check_date(form.get("join_date"), "Join date", today=today))
    collect("notes", check_optional_text(form.get("notes"), "Notes", 500))

    # When editing: the join date may not be later than the member's first subscription or payment,
    # otherwise the history would say they bought something before they joined.
    if member_id is not None and "join_date" in data:
        first = db.execute(
            """SELECT MIN(day) FROM (SELECT MIN(start_date) AS day FROM subscriptions WHERE member_id = :id
                                     UNION ALL
                                     SELECT MIN(p.payment_date) FROM payments p JOIN subscriptions s ON s.id = p.subscription_id
                                     WHERE s.member_id = :id)""", {"id": member_id}).fetchone()[0]
        if first and data["join_date"] > first:
            errors["join_date"] = f"The join date cannot be after the member's first subscription or payment ({fmt_date(first)})."
            data.pop("join_date")

    # Duplicates (the database also enforces this; here we give a friendly message).
    if "phone" in data:
        other = db.execute("SELECT first_name, last_name FROM members WHERE phone = ? AND id IS NOT ?",
                           (data["phone"], member_id)).fetchone()
        if other:
            errors["phone"] = f"This phone number already belongs to {other['first_name']} {other['last_name']}."
    if data.get("email"):
        other = db.execute("SELECT first_name, last_name FROM members WHERE email = ? AND id IS NOT ?",
                           (data["email"], member_id)).fetchone()
        if other:
            errors["email"] = f"This email already belongs to {other['first_name']} {other['last_name']}."

    # Trainer is optional; if given it must exist (and be active unless unchanged).
    trainer_text = (form.get("trainer_id") or "").strip()
    data["trainer_id"] = None
    if trainer_text:
        trainer = db.execute("SELECT id, is_active FROM trainers WHERE id = ?",
                             (parse_id(trainer_text) or -1,)).fetchone()
        current = get_member(member_id)["trainer_id"] if member_id else None
        if trainer is None:
            errors["trainer_id"] = "Please choose a trainer from the list."
        elif not trainer["is_active"] and trainer["id"] != current:
            errors["trainer_id"] = "This trainer is no longer active."
        else:
            data["trainer_id"] = trainer["id"]
    return data, errors


# --------------------------------------------------------------------------
# Saving
# --------------------------------------------------------------------------
def next_member_code(db):
    """GYM-0001, GYM-0002, ... (one more than the highest existing number)."""
    row = db.execute(
        "SELECT MAX(CAST(substr(member_code, 5) AS INTEGER)) FROM members WHERE member_code GLOB 'GYM-[0-9]*'"
    ).fetchone()
    return f"{MEMBER_CODE_PREFIX}{(row[0] or 0) + 1:04d}"


def create_member(data):
    """Insert a member with the next free membership ID. Returns (id, code)."""
    db = get_db()
    for _ in range(3):  # retry if two people are added at the very same moment
        code = next_member_code(db)
        try:
            with db:
                cursor = db.execute(
                    "INSERT INTO members (member_code, first_name, last_name, phone, email, gender, date_of_birth,"
                    " join_date, trainer_id, notes) VALUES (:code, :first_name, :last_name, :phone, :email, :gender,"
                    " :date_of_birth, :join_date, :trainer_id, :notes)", {**data, "code": code})
            return cursor.lastrowid, code
        except sqlite3.IntegrityError as error:
            if "member_code" not in str(error):
                raise
    raise ServiceError("Could not create a membership ID. Please try again.")


def update_member(member_id, data):
    """Save the edited details of a member."""
    with get_db() as db:
        db.execute(
            "UPDATE members SET first_name = :first_name, last_name = :last_name, phone = :phone, email = :email,"
            " gender = :gender, date_of_birth = :date_of_birth, join_date = :join_date, trainer_id = :trainer_id,"
            " notes = :notes WHERE id = :id", {**data, "id": member_id})


def delete_member(member_id):
    """Delete a member who has no subscriptions. Members with history are kept."""
    db = get_db()
    count = db.execute("SELECT COUNT(*) FROM subscriptions WHERE member_id = ?", (member_id,)).fetchone()[0]
    if count:
        raise ServiceError(
            f"This member has {count} subscription(s) with payment history, so they cannot be deleted. "
            "Their status will show as Expired once the subscription ends.")
    try:
        with db:
            db.execute("DELETE FROM members WHERE id = ?", (member_id,))
    except sqlite3.IntegrityError:
        raise ServiceError("This member is linked to other records and cannot be deleted.")
