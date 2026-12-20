"""Dashboard: the home page after login."""
from flask import Blueprint, render_template
from flask_login import login_required

from app.services import dashboard_service

bp = Blueprint("dashboard", __name__)


@bp.route("/")
@login_required
def index():
    """Show the dashboard with live statistics, charts and recent activity."""
    return render_template("dashboard/index.html", **dashboard_service.get_dashboard_data())
