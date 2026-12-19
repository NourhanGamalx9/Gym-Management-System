"""Members: list/search, add, view, edit, delete."""
from datetime import date

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import login_required

from app.services import member_service, trainer_service
from app.services.errors import ServiceError
from app.utils.decorators import admin_required

bp = Blueprint("members", __name__, url_prefix="/members")


@bp.route("/")
@login_required
def index():
    """List members with search and filters (status, trainer), one page at a time."""
    query = request.args.get("q", "")
    status = request.args.get("status", "")
    trainer = request.args.get("trainer", "")
    result = member_service.search_members(query, status, trainer, request.args.get("page", 1))
    return render_template(
        "members/index.html", members=result["members"], pagination=result["pagination"],
        query=query, status=status, trainer=trainer,
        trainers=trainer_service.search_trainers(), filters_used=bool(query or status or trainer))


@bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    """Show the 'add member' form; on submit validate and save it."""
    form, errors = {"join_date": date.today().isoformat()}, {}
    if request.method == "POST":
        form = request.form.to_dict()
        data, errors = member_service.validate_member(form)
        if not errors:
            member_id, code = member_service.create_member(data)
            flash(f"Member {data['first_name']} {data['last_name']} was added with ID {code}.", "success")
            return redirect(url_for("members.detail", member_id=member_id))
        flash("Please correct the highlighted fields.", "danger")
    return render_template("members/form.html", mode="create", form=form, errors=errors,
                           trainers=member_service.trainer_choices(form.get("trainer_id", "")),
                           today=date.today().isoformat())


@bp.route("/<int:member_id>")
@login_required
def detail(member_id):
    """Show one member: profile, subscriptions and payments."""
    member = member_service.get_member_detail(member_id)
    if member is None:
        abort(404)
    return render_template("members/detail.html", member=member)


@bp.route("/<int:member_id>/edit", methods=["GET", "POST"])
@login_required
def edit(member_id):
    """Show the edit form; on submit validate and update the member."""
    member = member_service.get_member(member_id)
    if member is None:
        abort(404)
    form, errors = {k: ("" if v is None else v) for k, v in member.items()}, {}
    if request.method == "POST":
        form = request.form.to_dict()
        data, errors = member_service.validate_member(form, member_id)
        if not errors:
            member_service.update_member(member_id, data)
            flash(f"Details of {data['first_name']} {data['last_name']} were updated.", "success")
            return redirect(url_for("members.detail", member_id=member_id))
        flash("Please correct the highlighted fields.", "danger")
    return render_template("members/form.html", mode="edit", form=form, errors=errors, member=member,
                           trainers=member_service.trainer_choices(member["trainer_id"]),
                           today=date.today().isoformat())


@bp.route("/<int:member_id>/delete", methods=["POST"])
@admin_required
def delete(member_id):
    """Delete a member who has no subscriptions (admin only)."""
    member = member_service.get_member(member_id)
    if member is None:
        abort(404)
    try:
        member_service.delete_member(member_id)
    except ServiceError as error:
        flash(str(error), "danger")
        return redirect(url_for("members.detail", member_id=member_id))
    flash(f"Member {member['first_name']} {member['last_name']} ({member['member_code']}) was deleted.", "success")
    return redirect(url_for("members.index"))
