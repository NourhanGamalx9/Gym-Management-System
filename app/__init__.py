"""Gym Management System - Flask application factory."""
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from flask import Flask, render_template, request, url_for
from werkzeug.routing import IntegerConverter

from app import db
from app.extensions import login_manager
from app.utils import csrf, formatting
from app.utils.navigation import visible_nav_items
from app.utils.security import load_secret_key
from app.utils.throttle import AttemptLimiter
from config import Config


class SafeIntegerConverter(IntegerConverter):
    """<int:...> in a URL: plain digits only, at most 18 of them (fits SQLite's integer).

    '/members/99999999999999999999' is then simply "page not found" instead of a crash.
    """
    regex = r"[0-9]{1,18}"


def create_app(test_config=None):
    """Build and configure the Flask app (the 'application factory' pattern).

    Using a function lets the tests create a separate app with a temporary
    database, while run.py creates the real one.
    """
    app = Flask(__name__)
    app.config["DATABASE"] = str(Config.DATABASE_PATH)
    app.config["SESSION_COOKIE_HTTPONLY"] = True   # JavaScript cannot read the cookie
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"  # not sent with cross-site POSTs
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=12)  # a login cookie stops working after 12 hours
    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024  # a form is never bigger than 1 MB
    app.config["LOGIN_MAX_ATTEMPTS"] = 5            # wrong passwords allowed ...
    app.config["LOGIN_WINDOW_SECONDS"] = 300        # ... within this time
    if test_config:
        app.config.update(test_config)

    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = load_secret_key(Path(app.config["DATABASE"]).parent / "secret.key")

    app.url_map.converters["int"] = SafeIntegerConverter
    app.extensions["login_limiter"] = AttemptLimiter(app.config["LOGIN_MAX_ATTEMPTS"], app.config["LOGIN_WINDOW_SECONDS"])
    db.init_db(app.config["DATABASE"])  # creates empty tables if the file is new
    db.init_app(app)
    csrf.init_app(app)
    formatting.register_filters(app)
    login_manager.init_app(app)

    from app.routes import auth, dashboard, members, payments, plans, reports, subscriptions, trainers, users
    for blueprint in (auth.bp, dashboard.bp, members.bp, trainers.bp, plans.bp, subscriptions.bp, payments.bp, reports.bp, users.bp):
        app.register_blueprint(blueprint)

    @app.template_global()
    def page_url(page):
        """URL of the current list page with another page number (keeps search and filters)."""
        args = request.args.to_dict()
        args["page"] = page
        return url_for(request.endpoint, **(request.view_args or {}), **args)

    register_error_handlers(app)
    register_security_headers(app)

    @app.context_processor
    def inject_globals():
        """Values every template can use (sidebar menu, date in the top bar, ...)."""
        from app.utils.constants import CURRENCY
        today = date.today()
        return {
            "app_name": "Gym Management System",
            "currency": CURRENCY,
            "nav_items": visible_nav_items(),
            "today_display": f"{today.strftime('%A')}, {today.day} {today.strftime('%B %Y')}",
        }

    return app


def register_error_handlers(app):
    messages = {
        400: ("Request not valid", None),
        403: ("Access denied", "Your account does not have permission to open this page."),
        404: ("Page not found", "The page you asked for does not exist."),
        405: ("Method not allowed", "This address cannot be used that way."),
        413: ("Request too large", "The data sent was too large. Please send less text."),
        500: ("Something went wrong", "An unexpected error occurred. Please try again."),
    }

    def make_handler(code):
        title, default_text = messages[code]

        def handler(error):
            text = default_text or getattr(error, "description", "") or "The request could not be processed."
            return render_template("errors/error.html", code=code, title=title, message=text), code
        return handler

    for code in messages:
        app.register_error_handler(code, make_handler(code))

    @app.errorhandler(sqlite3.Error)
    def database_error(error):
        """Any unexpected database problem: show a friendly page instead of a crash."""
        app.logger.exception("Database error")
        return render_template("errors/error.html", code=500, title="Database problem",
                               message="The database could not complete the request. Your change was not saved."), 500


def register_security_headers(app):
    @app.after_request
    def add_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        # Only our own files may run or load (no external scripts, frames or forms).
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
        # Pages hold private data: do not let the browser cache them, so the
        # Back button after logging out does not reveal them.
        if not response.headers.get("Cache-Control"):
            response.headers["Cache-Control"] = "no-store"
        return response
