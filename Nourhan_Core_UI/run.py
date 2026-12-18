"""Start the Gym Management System on this computer only.

    python run.py                  start the server, then open http://127.0.0.1:5000 yourself
    python run.py --open-browser   start the server and open the browser automatically
    python run.py --check          check that everything is ready (Python, packages, database) and exit
"""
import argparse
import sys

if sys.version_info < (3, 10):                       # checked first, before anything else is imported
    sys.exit("Python 3.10 or newer is required. You have Python %d.%d." % sys.version_info[:2])

import socket  # noqa: E402
import sqlite3  # noqa: E402
import threading  # noqa: E402
import webbrowser  # noqa: E402

from config import Config  # noqa: E402

URL = f"http://{Config.HOST}:{Config.PORT}"


def port_in_use(host=Config.HOST, port=Config.PORT):
    """True if something already listens on this address (for example the program is already running)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex((host, port)) == 0


def prepare_database():
    """Make sure the database exists and has data. Returns the Flask app, or None after printing the problem."""
    try:
        from flask import Flask  # noqa: F401  (a clear message if the packages are missing)
        import flask_login  # noqa: F401
    except ImportError as error:
        print(f"[ERROR] A required package is missing: {error.name}.")
        print("        Run start.bat again (it installs the packages), or: pip install -r requirements.txt")
        return None

    from app import create_app
    from app.db import database_has_data
    from scripts.seed_database import seed_database

    try:
        app = create_app()
        if not database_has_data(app.config["DATABASE"]):
            print("The database is empty or missing - creating it with sample data ...")
            seed_database(app.config["DATABASE"], reset=True)
    except (sqlite3.DatabaseError, OSError) as error:
        print(f"[ERROR] The database could not be opened: {error}")
        print(f"        File: {Config.DATABASE_PATH}")
        print("        If the file is damaged, restore your backup copy, or delete it to start again with the sample data.")
        return None
    return app


def main(argv=None):
    parser = argparse.ArgumentParser(description="Gym Management System")
    parser.add_argument("--open-browser", action="store_true", help="open the browser when the server is ready")
    parser.add_argument("--check", action="store_true", help="check the installation and exit")
    args = parser.parse_args(argv)

    app = prepare_database()
    if app is None:
        return 1
    if args.check:
        print(f"Everything is ready. Python {sys.version.split()[0]}, database: {Config.DATABASE_PATH}")
        return 0

    if port_in_use():
        print(f"Something is already running at {URL}.")
        print("If it is this program, just use the browser window that is already open.")
        print("Otherwise close the other program that uses port %d, then start again." % Config.PORT)
        if args.open_browser:
            webbrowser.open(URL)
        return 1

    print(f"Gym Management System is running at {URL}")
    print("Keep this window open while you work. Press CTRL+C to stop.")
    if args.open_browser:
        threading.Timer(1.5, webbrowser.open, args=[URL]).start()
    try:
        # Bound to 127.0.0.1: only reachable from this computer, never from the network.
        app.run(host=Config.HOST, port=Config.PORT, debug=Config.DEBUG)
    except OSError as error:
        print(f"[ERROR] The server could not start: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
