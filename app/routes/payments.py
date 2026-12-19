"""Payments: history with search and filters, record, correct, delete."""
from datetime import date

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.db import get_db
from app.services import payment_service
from app.services.errors import ServiceError
from app.utils.constants import PAYMENT_METHODS
from app.utils.decorators import admin_required
from app.utils.validators import parse_id

bp = Blueprint("payments", __name__, url_prefix="/payments")
METHOD_CHOICES = [(m, m.replace("_", " ").capitalize()) for m in PAYMENT_METHODS]


@bp.route("/")
@login_required
def index():
    """Payment history with search by member and filters for method and date."""
    query, method = request.args.get("q", ""), request.args.get("method", "")
    date_from, date_to = request.args.get("date_from", ""), request.args.get("date_to", "")
    result = payment_service.search_payments(query, method, date_from, date_to, request.args.get("page", 1))
    return render_template(
        "payments/index.html", payments=result["payments"], pagination=result["pagination"],
        total_amount=result["total_amount"], query=query, method=method, date_from=date_from, date_to=date_to,
        methods=METHOD_CHOICES, filters_used=bool(query or method or date_from or date_to))


@bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    """Record a payment for a subscription that still has a balance."""
    form, errors = {"payment_date": date.today().isoformat(), "method": PAYMENT_METHODS[0]}, {}
    if request.method == "GET":
        subscription_id = parse_id(request.args.get("subscription_id"))
        if subscription_id is not None:
            balance = payment_service.subscription_balance(get_db(), subscription_id)
            if balance is not None and balance[2] <= 0:
                flash("This subscription is already fully paid.", "info")
                return redirect(url_for("subscriptions.detail", subscription_id=subscription_id))
            form["subscription_id"] = str(subscription_id)
            if balance is not None:
                form["amount"] = f"{balance[2]:g}"
    else:
        form = request.form.to_dict()
        data, errors = payment_service.validate_payment(form)
        if not errors:
            try:
                payment_service.record_payment(data, current_user.id)
            except ServiceError as error:
                flash(str(error), "danger")
            else:
                flash("Payment recorded.", "success")
                return redirect(url_for("subscriptions.detail", subscription_id=data["subscription_id"]))
        else:
            flash("Please correct the highlighted fields.", "danger")
    return render_template("payments/form.html", mode="create", form=form, errors=errors,
                           subscriptions=payment_service.payable_subscriptions(), methods=METHOD_CHOICES,
                           today=date.today().isoformat())


@bp.route("/<int:payment_id>/edit", methods=["GET", "POST"])
@admin_required
def edit(payment_id):
    """Correct the amount, date or method of a payment (admin only)."""
    payment = payment_service.get_payment(payment_id)
    if payment is None:
        abort(404)
    form, errors = {"amount": f"{payment['amount']:g}", "payment_date": payment["payment_date"], "method": payment["method"]}, {}
    if request.method == "POST":
        form = request.form.to_dict()
        data, errors = payment_service.validate_payment(form, payment_id=payment_id)
        if not errors:
            try:
                payment_service.update_payment(payment_id, data)
            except ServiceError as error:
                flash(str(error), "danger")
            else:
                flash("Payment updated.", "success")
                return redirect(url_for("subscriptions.detail", subscription_id=payment["subscription_id"]))
        else:
            flash("Please correct the highlighted fields.", "danger")
    return render_template("payments/form.html", mode="edit", form=form, errors=errors, payment=payment,
                           methods=METHOD_CHOICES, today=date.today().isoformat())


@bp.route("/<int:payment_id>/delete", methods=["POST"])
@admin_required
def delete(payment_id):
    """Delete a payment (admin only); the subscription's balance goes up."""
    payment = payment_service.get_payment(payment_id)
    if payment is None:
        abort(404)
    try:
        payment_service.delete_payment(payment_id)
    except ServiceError as error:
        flash(str(error), "danger")
    else:
        flash("Payment deleted.", "success")
    return redirect(request.form.get("next") if (request.form.get("next") or "").startswith("/") and not (request.form.get("next") or "").startswith("//")
                    else url_for("payments.index"))
