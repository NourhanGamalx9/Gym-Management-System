"""Access-control decorators for routes.

    @login_required                  any logged-in user (from Flask-Login)
    @roles_required("admin", ...)    only the listed roles
    @admin_required                  admin only

Not logged in      -> redirected to the login page
Logged in, wrong role -> 403 "Access denied" page
"""
from functools import wraps

from flask import abort, current_app
from flask_login import current_user

from app.utils.constants import ROLE_ADMIN


def roles_required(*roles):
    """Decorator: only users with one of these roles may open the page."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                return current_app.login_manager.unauthorized()
            if current_user.role not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


admin_required = roles_required(ROLE_ADMIN)
