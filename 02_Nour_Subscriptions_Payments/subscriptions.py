"""Subscriptions: list, create, renew, view, delete."""
from datetime import date, timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.services import plan_service, subscription_service
from app.services.errors import ServiceError
from app.utils.constants import PAYMENT_METHODS
from app.utils.decorators import admin_required

bp = Blueprint("subscriptions", __name__, url_prefix="/subscriptions")


def _form_page(mode, form, errors, locked_member=None, previous=None):
    """Render the create/renew form."""
    today = date.today()
    return render_template(
        "subscriptions/form.html", mode=mode, form=form, errors=errors, members=subscription_service.member_choices(),
        plans=subscription_service.plan_choices(), locked_member=locked_member, previous=previous,
        today=today.isoformat(), max_start=(today + timedelta(days=subscription_service.MAX_ADVANCE_DAYS)).isoformat(),
        methods=[(m, m.replace("_", " ").capitalize()) for m in PAYMENT_METHODS])


@bp.route("/")
@login_required
def index():
    """List subscriptions with status chips, search and filters."""
    query = request.args.get("q", "")
    status = request.args.get("status", "")
    plan = request.args.get("plan", "")
    payment = request.args.get("payment", "")
    result = subscription_service.search_subscriptions(query, status, plan, payment, request.args.get("page", 1))
    return render_template(
        "subscriptions/index.html", subscriptions=result["subscriptions"], pagination=result["pagination"],
        counts=subscription_service.status_counts(), plans=plan_service.list_plans(),
        query=query, status=status, plan=plan, payment=payment, filters_used=bool(query or status or plan or payment))


@bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    """Sell a plan to a member, optionally with the first payment."""
    form, errors = {"start_date": date.today().isoformat(), "pay_now": "1", "method": PAYMENT_METHODS[0]}, {}
    if request.method == "GET":
        form["member_id"] = request.args.get("member_id", "")
    else:
        form = request.form.to_dict()
        data, errors = subscription_service.validate_subscription(form)
        if not errors:
            try:
                subscription_id = subscription_service.create_subscription(data, current_user.id)
            except ServiceError as error:
                flash(str(error), "danger")
            else:
                flash("Subscription created." + (" The first payment was recorded." if data["payment"] else ""), "success")
                return redirect(url_for("subscriptions.detail", subscription_id=subscription_id))
        else:
            flash("Please correct the highlighted fields.", "danger")
    return _form_page("create", form, errors)


@bp.route("/<int:subscription_id>/renew", methods=["GET", "POST"])
@login_required
def renew(subscription_id):
    """Create the next subscription for a member (same form as 'new', pre-filled)."""
    previous = subscription_service.get_subscription_detail(subscription_id)
    if previous is None:
        abort(404)
    form, errors = subscription_service.renewal_defaults(subscription_id), {}
    plan = next((p for p in subscription_service.plan_choices() if str(p["id"]) == form["plan_id"]), None)
    form["amount"] = f"{plan['price']:g}" if plan else ""
    if request.method == "POST":
        form = request.form.to_dict()
        form["member_id"] = str(previous["member_id"])            # the member cannot be changed when renewing
        data, errors = subscription_service.validate_subscription(form)
        if not errors:
            try:
                new_id = subscription_service.create_subscription(data, current_user.id)
            except ServiceError as error:
                flash(str(error), "danger")
            else:
                flash("Subscription renewed." + (" The first payment was recorded." if data["payment"] else ""), "success")
                return redirect(url_for("subscriptions.detail", subscription_id=new_id))
        else:
            flash("Please correct the highlighted fields.", "danger")
    return _form_page("renew", form, errors, locked_member=previous, previous=previous)


@bp.route("/<int:subscription_id>")
@login_required
def detail(subscription_id):
    """Show one subscription with its price, balance and payments."""
    subscription = subscription_service.get_subscription_detail(subscription_id)
    if subscription is None:
        abort(404)
    return render_template("subscriptions/detail.html", subscription=subscription)


@bp.route("/<int:subscription_id>/delete", methods=["POST"])
@admin_required
def delete(subscription_id):
    """Delete a subscription that has no payments (admin only)."""
    subscription = subscription_service.get_subscription(subscription_id)
    if subscription is None:
        abort(404)
    try:
        subscription_service.delete_subscription(subscription_id)
    except ServiceError as error:
        flash(str(error), "danger")
        return redirect(url_for("subscriptions.detail", subscription_id=subscription_id))
    flash("Subscription deleted.", "success")
    return redirect(url_for("subscriptions.index"))
