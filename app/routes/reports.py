"""Reports & Statistics.

Membership report: both roles.   Revenue report: admin only (financial information).
"""
from datetime import date

from flask import Blueprint, abort, flash, render_template, request
from flask_login import login_required

from app.services import report_service as reports
from app.utils.constants import MEMBER_ACTIVE, MEMBER_EXPIRED, MEMBER_INACTIVE
from app.utils.csv_export import csv_response
from app.utils.decorators import admin_required

bp = Blueprint("reports", __name__, url_prefix="/reports")


@bp.route("/")
@login_required
def index():
    """Membership report (the first tab of the Reports page)."""
    expiring_days = reports.choose(request.args.get("expiring"), reports.EXPIRING_CHOICES, 7)
    lapsed_days = reports.choose(request.args.get("lapsed"), reports.LAPSED_CHOICES, 30)
    report = reports.membership_report(date.today(), expiring_days, lapsed_days)
    return render_template("reports/membership.html", report=report, today=date.today(),
                           expiring_choices=reports.EXPIRING_CHOICES, lapsed_choices=reports.LAPSED_CHOICES,
                           renewal_days=reports.RENEWAL_WINDOW_DAYS)


@bp.route("/membership.csv")
@login_required
def membership_csv():
    """Download the member list (optionally one status) as a CSV file."""
    status = request.args.get("status", "")
    if status not in ("", MEMBER_ACTIVE, MEMBER_EXPIRED, MEMBER_INACTIVE):
        abort(400, description="Unknown status.")
    today = date.today()
    rows = reports.membership_csv_rows(status, today)
    return csv_response(f"members_{status or 'all'}_{today.isoformat()}.csv", reports.MEMBERSHIP_CSV_HEADER, rows)


@bp.route("/revenue")
@admin_required
def revenue():
    """Revenue report for a chosen period (admin only: it shows financial data)."""
    today = date.today()
    date_from, date_to, preset, error = reports.parse_period(request.args, today)
    if error:
        flash(error + " Showing the last 12 months instead.", "danger")
    report = reports.revenue_report(date_from, date_to, today)
    return render_template("reports/revenue.html", report=report, date_from=date_from, date_to=date_to, preset=preset,
                           presets=[(key, reports.PRESET_LABELS[key]) for key in reports.PRESETS], today=today)


@bp.route("/revenue.csv")
@admin_required
def revenue_csv():
    """Download the revenue monthly summary or all payments of a period as CSV (admin only)."""
    today = date.today()
    date_from, date_to, _, error = reports.parse_period(request.args, today)
    if error:
        abort(400, description=error)
    kind = request.args.get("kind", "payments")
    span = f"{date_from.isoformat()}_to_{date_to.isoformat()}"
    if kind == "monthly":
        report = reports.revenue_report(date_from, date_to, today)
        return csv_response(f"revenue_monthly_{span}.csv", reports.REVENUE_MONTHLY_HEADER, reports.revenue_monthly_rows(report))
    if kind == "payments":
        return csv_response(f"revenue_payments_{span}.csv", reports.REVENUE_PAYMENTS_HEADER,
                            reports.revenue_payment_rows(date_from, date_to))
    abort(400, description="Unknown export type.")
