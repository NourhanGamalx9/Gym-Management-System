"""Lightweight CSRF protection (replaces Flask-WTF).

CSRF attack: another website makes your browser send a POST to our app while
you are logged in. Defence: every form carries a secret token that only our
own pages know. A POST without the correct token is rejected.

How it works:
  1. A random token is stored in the user's session cookie.
  2. Templates add it to each form:  <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
  3. Before every POST/PUT/PATCH/DELETE request we compare the submitted token
     with the session token.
"""
import hmac
import secrets

from flask import abort, request, session

SESSION_KEY = "csrf_token"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


def generate_csrf_token():
    """Return this session's token, creating it the first time it is needed."""
    token = session.get(SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[SESSION_KEY] = token
    return token


def protect():
    """Reject unsafe requests that do not carry the correct token."""
    if request.method in SAFE_METHODS:
        return
    sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
    expected = session.get(SESSION_KEY, "")
    # compare_digest avoids timing leaks; bytes avoid errors on non-ASCII input.
    if not expected or not hmac.compare_digest(sent.encode(), expected.encode()):
        abort(400, description="Your form has expired or is invalid. Please go back, reload the page and try again.")


def init_app(app):
    """Attach the CSRF check and the csrf_token() template function to the app."""
    app.before_request(protect)
    app.jinja_env.globals["csrf_token"] = generate_csrf_token
