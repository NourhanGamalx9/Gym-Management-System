"""User model (login accounts)."""
import hmac
from dataclasses import dataclass

from flask import current_app

from werkzeug.security import check_password_hash, generate_password_hash

from app.models.base import RowModel
from app.utils.constants import ROLE_ADMIN


def hash_password(plain_password):
    """Return a salted hash. pbkdf2:sha256 works on every Python/Windows build."""
    return generate_password_hash(plain_password, method="pbkdf2:sha256")


@dataclass
class User(RowModel):
    id: int
    username: str
    password_hash: str
    full_name: str
    role: str
    is_active: int
    created_at: str

    @property
    def is_admin(self):
        return self.role == ROLE_ADMIN

    def check_password(self, plain_password):
        """Compare a typed password with the stored hash."""
        return check_password_hash(self.password_hash, plain_password)

    # --- Flask-Login interface -------------------------------------------------
    # Flask-Login needs these four members. (is_active is already a field
    # above: 1 = can log in, 0 = account disabled.)
    @property
    def is_authenticated(self):
        return True

    @property
    def is_anonymous(self):
        return False

    def session_token(self):
        """A value that changes whenever the password changes (HMAC of the password hash).

        It is stored in the login session together with the user id, so changing or resetting a
        password immediately ends every other session of that user. The hash itself never
        leaves the server.
        """
        key = current_app.config["SECRET_KEY"].encode()
        return hmac.new(key, self.password_hash.encode(), "sha256").hexdigest()[:24]

    def get_id(self):
        return f"{self.id}.{self.session_token()}"
