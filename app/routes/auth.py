"""Login, logout and changing your own password."""
from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.services import auth_service, user_service
from app.utils.security import is_safe_redirect_url
from app.utils.validators import clean_text

bp = Blueprint("auth", __name__)

MAX_USERNAME_LENGTH = 50
MAX_PASSWORD_LENGTH = 128

LOGIN_ERRORS = {
    # The same message for a wrong username and a wrong password on purpose.
    auth_service.ERROR_INVALID: "Invalid username or password.",
    auth_service.ERROR_DISABLED: "This account has been disabled. Please contact the administrator.",
}


@bp.route("/login", methods=["GET", "POST"])
def login():
    """Show the login form and check the username and password (with a limit on wrong attempts)."""
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    username = ""
    if request.method == "POST":
        username = clean_text(request.form.get("username"))
        password = request.form.get("password") or ""

        if not username or not password:
            flash("Please enter both your username and password.", "danger")
        elif len(username) > MAX_USERNAME_LENGTH or len(password) > MAX_PASSWORD_LENGTH:
            flash(LOGIN_ERRORS[auth_service.ERROR_INVALID], "danger")
        elif wait := _limiter().seconds_to_wait(_login_key(username)):
            flash(f"Too many failed attempts. Please wait {_minutes(wait)} and try again.", "danger")
            return render_template("auth/login.html", username=username), 429
        else:
            user, error = auth_service.authenticate(username, password)
            if user:
                _limiter().reset(_login_key(username))
                session.clear()      # new session after login (prevents session fixation)
                login_user(user)
                flash(f"Welcome back, {user.full_name}.", "success")
                next_url = request.args.get("next")
                return redirect(next_url if is_safe_redirect_url(next_url) else url_for("dashboard.index"))
            if error == auth_service.ERROR_INVALID:
                _limiter().register_failure(_login_key(username))
            flash(LOGIN_ERRORS[error], "danger")

    return render_template("auth/login.html", username=username)


@bp.route("/logout", methods=["POST"])  # POST only: a link/image cannot log you out
@login_required
def logout():
    """End the session. POST only, so a link on another website cannot log you out."""
    logout_user()
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


@bp.route("/account/password", methods=["GET", "POST"])
@login_required
def change_password():
    """Any logged-in user can change their own password (the current one is required)."""
    errors = {}
    if request.method == "POST":
        key = f"password|{current_user.id}"
        wait = _limiter().seconds_to_wait(key)
        current = request.form.get("current_password") or ""
        if wait:
            flash(f"Too many wrong attempts. Please wait {_minutes(wait)} and try again.", "danger")
            return render_template("auth/change_password.html", errors=errors), 429
        if not current_user.check_password(current):
            _limiter().register_failure(key)
            errors["current_password"] = "The current password is not correct."
        else:
            new_password, errors = user_service.validate_new_password(request.form, current_user.username)
            if not errors and new_password == current:
                errors["password"] = "The new password must be different from the current one."
        if not errors:
            _limiter().reset(key)
            user_service.set_password(current_user.id, new_password)
            updated = user_service.reload_user(current_user.id)
            session.clear()
            login_user(updated)          # other sessions end; this one continues with the new password
            flash("Your password was changed.", "success")
            return redirect(url_for("dashboard.index"))
        flash("Your password was not changed. Please check the highlighted fields.", "danger")
    return render_template("auth/change_password.html", errors=errors)


def _limiter():
    return current_app.extensions["login_limiter"]


def _login_key(username):
    return f"{request.remote_addr}|{username.lower()}"


def _minutes(seconds):
    minutes = max(1, -(-seconds // 60))
    return f"{minutes} minute{'s' if minutes != 1 else ''}"
