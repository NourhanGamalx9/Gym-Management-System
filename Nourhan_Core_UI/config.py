"""Project-wide settings.

All paths are built from this file's location, so the project can be copied
to any folder or computer without editing anything.
"""
import os
from pathlib import Path

# Folder that contains config.py (the project root).
BASE_DIR = Path(__file__).resolve().parent


class Config:
    # SQLite database file, stored inside the project (instance/gym.db).
    # GYM_DATABASE (optional environment variable) points to another file, e.g. for tests.
    DATABASE_PATH = Path(os.environ.get("GYM_DATABASE") or BASE_DIR / "instance" / "gym.db")

    # The server only listens on this computer (never exposed to the network).
    HOST = "127.0.0.1"
    PORT = 5000
    DEBUG = False
