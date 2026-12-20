"""SQLite connection and database initialisation.

connect() / init_db() do not need a running Flask app, so the seed script
and the tests can use them directly. get_db() is the Flask part: it gives
each web request its own connection and closes it when the request ends.
"""
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from flask import current_app, g

from config import Config

# schema.sql lives next to this file.
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def connect(db_path=None):
    """Open a connection with rows accessible by column name.

    Foreign key enforcement is OFF by default in SQLite and must be switched
    on for every new connection - that is what the PRAGMA below does.
    """
    path = Path(db_path or Config.DATABASE_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)  # create instance/ if missing
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path=None):
    """Create all tables (safe to call repeatedly: uses IF NOT EXISTS)."""
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    with closing(connect(db_path)) as conn:
        conn.executescript(schema)
        conn.commit()


def database_has_data(db_path=None):
    """True if the database file exists and already contains user accounts."""
    path = Path(db_path or Config.DATABASE_PATH)
    if not path.exists():
        return False
    with closing(connect(path)) as conn:
        try:
            return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0
        except sqlite3.OperationalError:  # tables do not exist yet
            return False


# --- Flask integration --------------------------------------------------------
def get_db():
    """Return the connection for the current request (opened on first use)."""
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(error=None):
    """Close the request's connection (registered to run after every request)."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_app(app):
    app.teardown_appcontext(close_db)


@contextmanager
def write_transaction(db):
    """Run several changes as ONE all-or-nothing step, with the database locked for writing.

    Used where we must check something and then save (for example: check that a
    payment does not exceed the balance, then insert it). BEGIN IMMEDIATE takes
    the write lock first, so two requests arriving at the same moment cannot both
    pass the check. If anything fails, every change is rolled back.
    """
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
