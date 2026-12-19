"""Trainers: everyone can view; only admins can add, edit or delete."""
from datetime import date

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import login_required

from app.services import trainer_service
from app.services.errors import ServiceError
from app.utils.decorators import admin_required

bp = Blueprint("trainers", __name__, url_prefix="/trainers")


@bp.route("/")
@login_required
def index():
    """List trainers with search and a status filter."""
    query, status = request.args.get("q", ""), request.args.get("status", "")
    return render_template("trainers/index.html", trainers=trainer_service.search_trainers(query, status),
                           query=query, status=status)


@bp.route("/<int:trainer_id>")
@login_required
def detail(trainer_id):
    """Show one trainer and the members assigned to them."""
    trainer = trainer_service.get_trainer_detail(trainer_id)
    if trainer is None:
        abort(404)
    return render_template("trainers/detail.html", trainer=trainer)


@bp.route("/new", methods=["GET", "POST"])
@admin_required
def create():
    """Add a trainer (admin only)."""
    form, errors = {"hire_date": date.today().isoformat(), "is_active": "1"}, {}
    if request.method == "POST":
        form = request.form.to_dict()
        data, errors = trainer_service.validate_trainer(form)
        if not errors:
            trainer_id = trainer_service.create_trainer(data)
            flash(f"Trainer {data['first_name']} {data['last_name']} was added.", "success")
            return redirect(url_for("trainers.detail", trainer_id=trainer_id))
        flash("Please correct the highlighted fields.", "danger")
    return render_template("trainers/form.html", mode="create", form=form, errors=errors, today=date.today().isoformat())


@bp.route("/<int:trainer_id>/edit", methods=["GET", "POST"])
@admin_required
def edit(trainer_id):
    """Edit a trainer (admin only)."""
    trainer = trainer_service.get_trainer(trainer_id)
    if trainer is None:
        abort(404)
    form, errors = {k: ("" if v is None else v) for k, v in trainer.items()}, {}
    form["is_active"] = "1" if trainer["is_active"] else ""
    if request.method == "POST":
        form = request.form.to_dict()
        data, errors = trainer_service.validate_trainer(form, trainer_id)
        if not errors:
            trainer_service.update_trainer(trainer_id, data)
            flash(f"Trainer {data['first_name']} {data['last_name']} was updated.", "success")
            return redirect(url_for("trainers.detail", trainer_id=trainer_id))
        flash("Please correct the highlighted fields.", "danger")
    return render_template("trainers/form.html", mode="edit", form=form, errors=errors, trainer=trainer,
                           today=date.today().isoformat())


@bp.route("/<int:trainer_id>/delete", methods=["POST"])
@admin_required
def delete(trainer_id):
    """Delete a trainer; their members stay and become 'no trainer' (admin only)."""
    trainer = trainer_service.get_trainer(trainer_id)
    if trainer is None:
        abort(404)
    try:
        unassigned = trainer_service.delete_trainer(trainer_id)
    except ServiceError as error:
        flash(str(error), "danger")
        return redirect(url_for("trainers.detail", trainer_id=trainer_id))
    message = f"Trainer {trainer['first_name']} {trainer['last_name']} was deleted."
    if unassigned:
        message += f" {unassigned} member(s) now have no trainer."
    flash(message, "success")
    return redirect(url_for("trainers.index"))
