"""User management (administrators only): create, edit, disable/enable, reset passwords.

Accounts are never deleted: payments and subscriptions keep the name of the person who
recorded them, so a leaving employee is simply disabled.
"""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.services import user_service
from app.services.errors import ServiceError
from app.utils.constants import ROLE_STAFF
from app.utils.decorators import admin_required

bp = Blueprint("users", __name__, url_prefix="/users")


def _form_without_passwords():
    """What was typed, but never the passwords (they are not sent back to the browser)."""
    return {key: value for key, value in request.form.to_dict().items() if "password" not in key}


@bp.route("/")
@admin_required
def index():
    """List the accounts that can log in."""
    return render_template("users/index.html", users=user_service.list_users())


@bp.route("/new", methods=["GET", "POST"])
@admin_required
def create():
    """Create an account with a first password."""
    form, errors = {"role": ROLE_STAFF, "is_active": "1"}, {}
    if request.method == "POST":
        form = _form_without_passwords()
        data, errors = user_service.validate_new_user(request.form)
        if not errors:
            try:
                user_service.create_user(data)
            except ServiceError as error:
                flash(str(error), "danger")
            else:
                flash(f"Account {data['username']} was created. Give the password to {data['full_name']}; "
                      "they can change it from the menu at the top right.", "success")
                return redirect(url_for("users.index"))
        else:
            flash("Please correct the highlighted fields.", "danger")
    return render_template("users/form.html", mode="create", form=form, errors=errors)


@bp.route("/<int:user_id>/edit", methods=["GET", "POST"])
@admin_required
def edit(user_id):
    """Change an account's name, role or active state."""
    user = user_service.get_user(user_id)
    if user is None:
        abort(404)
    form = {"full_name": user["full_name"], "role": user["role"], "is_active": "1" if user["is_active"] else ""}
    errors = {}
    is_self = user_id == current_user.id
    if request.method == "POST":
        form = _form_without_passwords()
        data, errors = user_service.validate_user_update(request.form, user)
        if is_self:                                    # your own role and status cannot be changed here
            data["role"], data["is_active"] = user["role"], user["is_active"]
            errors.pop("role", None)
        if not errors:
            try:
                user_service.update_user(user_id, data, current_user.id)
            except ServiceError as error:
                flash(str(error), "danger")
            else:
                flash(f"Account {user['username']} was updated.", "success")
                return redirect(url_for("users.index"))
        else:
            flash("Please correct the highlighted fields.", "danger")
    return render_template("users/form.html", mode="edit", form=form, errors=errors, user=user, is_self=is_self)


@bp.route("/<int:user_id>/password", methods=["GET", "POST"])
@admin_required
def reset_password(user_id):
    """Set a new password for another user; their sessions are signed out."""
    user = user_service.get_user(user_id)
    if user is None:
        abort(404)
    if user_id == current_user.id:
        flash("To change your own password, use 'Change password' in the menu at the top right.", "info")
        return redirect(url_for("auth.change_password"))
    errors = {}
    if request.method == "POST":
        password, errors = user_service.validate_new_password(request.form, user["username"])
        if not errors:
            try:
                user_service.set_password(user_id, password)
            except ServiceError as error:
                flash(str(error), "danger")
            else:
                flash(f"The password of {user['username']} was changed. Any session of that user was signed out.", "success")
                return redirect(url_for("users.index"))
        else:
            flash("Please correct the highlighted fields.", "danger")
    return render_template("users/password.html", user=user, errors=errors)


@bp.route("/<int:user_id>/toggle", methods=["POST"])
@admin_required
def toggle(user_id):
    """Disable or enable an account."""
    user = user_service.get_user(user_id)
    if user is None:
        abort(404)
    try:
        user_service.set_active(user_id, not user["is_active"], current_user.id)
    except ServiceError as error:
        flash(str(error), "danger")
    else:
        flash(f"Account {user['username']} is now {'disabled' if user['is_active'] else 'active'}.", "success")
    return redirect(url_for("users.index"))
