"""Authentication logic: finding users and checking passwords."""
from werkzeug.security import check_password_hash

from app.db import get_db
from app.models.user import User, hash_password

# Used when the username does not exist, so a wrong username takes as long to
# reject as a wrong password (prevents guessing valid usernames by timing).
_DUMMY_HASH = hash_password("not-a-real-password")

ERROR_INVALID = "invalid"
ERROR_DISABLED = "disabled"


def get_user_by_id(user_id):
    """Load a user by id, or None."""
    row = get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return User.from_row(row)


def get_user_by_username(username):
    # The column is COLLATE NOCASE, so 'Admin' and 'admin' find the same user.
    """Load a user by username (not case-sensitive), or None."""
    row = get_db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    return User.from_row(row)


def authenticate(username, password):
    """Check a login attempt. Returns (user, None) or (None, error_code)."""
    user = get_user_by_username(username)
    if user is None:
        check_password_hash(_DUMMY_HASH, password)
        return None, ERROR_INVALID
    if not user.check_password(password):
        return None, ERROR_INVALID
    if not user.is_active:  # only revealed after the correct password
        return None, ERROR_DISABLED
    return user, None
