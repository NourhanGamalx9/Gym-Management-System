"""User accounts: listing, creating, editing, disabling and password changes (admin tools)."""
import sqlite3

from app.db import get_db, write_transaction
from app.models.user import User, hash_password
from app.services.errors import ServiceError
from app.utils.constants import ROLE_ADMIN, ROLES
from app.utils.validators import check_choice, check_new_password, check_person_name, check_username


def list_users():
    """All accounts, with how much each one has recorded (shows whether an account has history)."""
    rows = get_db().execute(
        """SELECT u.*, (SELECT COUNT(*) FROM payments WHERE received_by = u.id) AS payments_received,
                  (SELECT COUNT(*) FROM subscriptions WHERE created_by = u.id) AS subscriptions_created
           FROM users u ORDER BY u.is_active DESC, u.role, u.username COLLATE NOCASE""").fetchall()
    return [dict(r) for r in rows]


def get_user(user_id):
    """One account as a dictionary, or None."""
    row = get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def active_admin_count(db):
    """How many active administrators exist."""
    return db.execute("SELECT COUNT(*) FROM users WHERE role = ? AND is_active = 1", (ROLE_ADMIN,)).fetchone()[0]


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------
def _collect(data, errors, field, result):
    value, error = result
    if error:
        errors[field] = error
    else:
        data[field] = value


def validate_new_user(form):
    """Returns (data, errors) for the 'new user' form."""
    data, errors = {}, {}
    _collect(data, errors, "username", check_username(form.get("username")))
    _collect(data, errors, "full_name", check_person_name(form.get("full_name"), "Full name", 60))
    _collect(data, errors, "role", check_choice(form.get("role"), "Role", ROLES))
    data["is_active"] = 1 if form.get("is_active") else 0

    if "username" in data and get_db().execute("SELECT 1 FROM users WHERE username = ?", (data["username"],)).fetchone():
        errors["username"] = "This username is already taken."
    _collect(data, errors, "password", check_new_password(form.get("password"), data.get("username", "")))
    if "password" in data and form.get("password") != form.get("password_confirm"):
        errors["password_confirm"] = "The two passwords are not the same."
    return data, errors


def validate_user_update(form, user):
    """Edit form: full name, role and active switch (the username never changes)."""
    data, errors = {}, {}
    _collect(data, errors, "full_name", check_person_name(form.get("full_name"), "Full name", 60))
    _collect(data, errors, "role", check_choice(form.get("role"), "Role", ROLES))
    data["is_active"] = 1 if form.get("is_active") else 0
    return data, errors


def validate_new_password(form, username=""):
    """The two password fields of a reset / change form. Returns (password, errors)."""
    errors = {}
    password, error = check_new_password(form.get("password"), username)
    if error:
        errors["password"] = error
    elif form.get("password") != form.get("password_confirm"):
        errors["password_confirm"] = "The two passwords are not the same."
    return password, errors


# --------------------------------------------------------------------------
# Saving (the safety rules live here, inside one locked transaction)
# --------------------------------------------------------------------------
def create_user(data):
    """Insert a new account with a hashed password and return its id."""
    try:
        with write_transaction(get_db()) as db:
            return db.execute(
                "INSERT INTO users (username, password_hash, full_name, role, is_active) VALUES (?, ?, ?, ?, ?)",
                (data["username"], hash_password(data["password"]), data["full_name"], data["role"], data["is_active"])).lastrowid
    except sqlite3.IntegrityError:
        raise ServiceError("This username is already taken.")


def update_user(user_id, data, actor_id):
    """Change name / role / active state, keeping the system usable and the actor safe."""
    db = get_db()
    with write_transaction(db):
        user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if user is None:
            raise ServiceError("This user no longer exists.")
        if user_id == actor_id and (data["role"] != user["role"] or not data["is_active"]):
            raise ServiceError("You cannot change your own role or disable your own account. Ask another administrator.")
        _protect_last_admin(db, user, data["role"], data["is_active"])
        db.execute("UPDATE users SET full_name = ?, role = ?, is_active = ? WHERE id = ?",
                   (data["full_name"], data["role"], data["is_active"], user_id))


def set_active(user_id, active, actor_id):
    """Disable or enable an account, never leaving the system without an active administrator."""
    db = get_db()
    with write_transaction(db):
        user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if user is None:
            raise ServiceError("This user no longer exists.")
        if user_id == actor_id and not active:
            raise ServiceError("You cannot disable your own account.")
        _protect_last_admin(db, user, user["role"], 1 if active else 0)
        db.execute("UPDATE users SET is_active = ? WHERE id = ?", (1 if active else 0, user_id))
    return user["username"]


def _protect_last_admin(db, user, new_role, new_active):
    """The system must always keep at least one active administrator."""
    loses_admin_power = user["role"] == ROLE_ADMIN and user["is_active"] and (new_role != ROLE_ADMIN or not new_active)
    if loses_admin_power and active_admin_count(db) <= 1:
        raise ServiceError("At least one active administrator is required, so this change is not allowed.")


def set_password(user_id, new_password):
    """Store a new password. Every login session of that user stops working (see User.session_token)."""
    with write_transaction(get_db()) as db:
        if db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(new_password), user_id)).rowcount != 1:
            raise ServiceError("This user no longer exists.")


def reload_user(user_id):
    """Load a fresh User object (after its password changed)."""
    return User.from_row(get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())
