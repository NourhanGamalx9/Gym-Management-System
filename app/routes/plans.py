"""Membership plans: everyone can view; only admins can change them."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import login_required

from app.services import plan_service
from app.services.errors import ServiceError
from app.utils.decorators import admin_required

bp = Blueprint("plans", __name__, url_prefix="/plans")


@bp.route("/")
@login_required
def index():
    """Show the membership plans as cards (all, active or inactive)."""
    status = request.args.get("status", "")
    return render_template("plans/index.html", plans=plan_service.list_plans(status), status=status)


@bp.route("/new", methods=["GET", "POST"])
@admin_required
def create():
    """Create a membership plan (admin only)."""
    form, errors = {"is_active": "1"}, {}
    if request.method == "POST":
        form = request.form.to_dict()
        data, errors = plan_service.validate_plan(form)
        if not errors:
            plan_service.create_plan(data)
            flash(f"Plan {data['name']} was created.", "success")
            return redirect(url_for("plans.index"))
        flash("Please correct the highlighted fields.", "danger")
    return render_template("plans/form.html", mode="create", form=form, errors=errors)


@bp.route("/<int:plan_id>/edit", methods=["GET", "POST"])
@admin_required
def edit(plan_id):
    """Edit a plan; subscriptions already sold are not changed (admin only)."""
    plan = plan_service.get_plan(plan_id)
    if plan is None:
        abort(404)
    form, errors = {k: ("" if v is None else v) for k, v in plan.items()}, {}
    form["is_active"] = "1" if plan["is_active"] else ""
    if request.method == "POST":
        form = request.form.to_dict()
        data, errors = plan_service.validate_plan(form, plan_id)
        if not errors:
            plan_service.update_plan(plan_id, data)
            flash(f"Plan {data['name']} was updated.", "success")
            return redirect(url_for("plans.index"))
        flash("Please correct the highlighted fields.", "danger")
    return render_template("plans/form.html", mode="edit", form=form, errors=errors, plan=plan)


@bp.route("/<int:plan_id>/toggle", methods=["POST"])
@admin_required
def toggle(plan_id):
    """Activate or deactivate a plan (admin only)."""
    plan = plan_service.get_plan(plan_id)
    if plan is None:
        abort(404)
    plan_service.set_plan_active(plan_id, not plan["is_active"])
    flash(f"Plan {plan['name']} is now {'inactive' if plan['is_active'] else 'active'}.", "success")
    return redirect(url_for("plans.index"))


@bp.route("/<int:plan_id>/delete", methods=["POST"])
@admin_required
def delete(plan_id):
    """Delete a plan that was never sold (admin only)."""
    plan = plan_service.get_plan(plan_id)
    if plan is None:
        abort(404)
    try:
        plan_service.delete_plan(plan_id)
    except ServiceError as error:
        flash(str(error), "danger")
    else:
        flash(f"Plan {plan['name']} was deleted.", "success")
    return redirect(url_for("plans.index"))
