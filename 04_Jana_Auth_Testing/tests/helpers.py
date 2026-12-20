"""Shared helpers for the web tests.

The sample database is built ONCE per test run. Every test then gets its own
private copy, so tests can change data freely without affecting each other.
"""
import atexit
import re
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app import create_app  # noqa: E402
from app.db import connect  # noqa: E402
from scripts.seed_database import seed_database  # noqa: E402

TODAY = date.today()
_template = {}


def token_from(html):
    """Read the CSRF token out of a page's hidden form field."""
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    return match.group(1) if match else None


def log_in(client, username, password):
    """Log a test client in through the real login form."""
    page = client.get("/login")
    return client.post("/login", data={
        "username": username, "password": password,
        "csrf_token": token_from(page.get_data(as_text=True)),
    })


def template_db():
    if "path" not in _template:
        folder = tempfile.mkdtemp()
        atexit.register(shutil.rmtree, folder, True)
        path = Path(folder) / "template.db"
        _template.update(folder=folder, path=path, summary=seed_database(path, today=TODAY, reset=True))
    return _template


class WebTestCase(unittest.TestCase):
    """Fresh app + private copy of the sample database for every test."""

    def setUp(self):
        template = template_db()
        self.summary = template["summary"]
        self.db_path = Path(tempfile.mkdtemp(dir=template["folder"])) / "test.db"
        shutil.copy(template["path"], self.db_path)
        self.app = create_app({"TESTING": True, "DATABASE": str(self.db_path), "SECRET_KEY": "test"})
        self.client = self.app.test_client()
        self.conn = connect(self.db_path)

    def tearDown(self):
        self.conn.close()

    # -- convenience ---------------------------------------------------------
    def login(self, role="admin"):
        username, password = ("admin", "Admin@123") if role == "admin" else ("staff", "Staff@123")
        log_in(self.client, username, password)

    def token(self):
        return token_from(self.client.get("/").get_data(as_text=True))

    def post(self, url, data=None, token=True, **kwargs):
        """POST with a valid CSRF token (token=False sends none)."""
        data = dict(data or {})
        if token:
            data["csrf_token"] = self.token()
        return self.client.post(url, data=data, **kwargs)

    def html(self, url):
        return self.client.get(url).get_data(as_text=True)

    def scalar(self, sql, params=()):
        return self.conn.execute(sql, params).fetchone()[0]
