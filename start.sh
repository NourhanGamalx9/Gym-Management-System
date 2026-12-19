#!/usr/bin/env bash
# Gym Management System - start script for Linux and macOS (same steps as start.bat)
set -e
cd "$(dirname "$0")"

PY=""
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>/dev/null; then
        PY="$candidate"; break
    fi
done
if [ -z "$PY" ]; then
    echo "[ERROR] Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/ and run this script again."
    exit 1
fi
echo "[1/4] Python found: $($PY --version)"

if [ ! -x ".venv/bin/python" ]; then
    echo "[2/4] Creating the private Python environment (first start only) ..."
    "$PY" -m venv .venv || { echo "[ERROR] Could not create the Python environment."; exit 1; }
else
    echo "[2/4] Python environment found."
fi

if ! .venv/bin/python -c "import flask, flask_login, werkzeug" 2>/dev/null; then
    echo "[3/4] Installing the required packages (needs internet this one time) ..."
    if ls wheels/*.whl >/dev/null 2>&1; then
        .venv/bin/python -m pip install --no-index --find-links wheels -r requirements.txt >/dev/null 2>&1 || true
    fi
    if ! .venv/bin/python -c "import flask, flask_login, werkzeug" 2>/dev/null; then
        .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt \
            || { echo "[ERROR] The required packages could not be installed (is the internet available?)."; exit 1; }
    fi
else
    echo "[3/4] Packages found."
fi

echo "[4/4] Checking the database ..."
.venv/bin/python run.py --check
echo
echo "Starting. Open http://127.0.0.1:5000 if the browser does not open by itself. Press CTRL+C to stop."
exec .venv/bin/python run.py --open-browser
