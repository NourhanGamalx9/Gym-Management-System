"""Phase 9: the start-up path (run.py --check, port check, start script) works from any folder."""
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import run  # noqa: E402


def run_check(database, *args):
    env = {**os.environ, "GYM_DATABASE": str(database)}
    return subprocess.run([sys.executable, str(ROOT / "run.py"), "--check", *args], capture_output=True, text=True, env=env, cwd=ROOT, timeout=120)


class TestLauncher(unittest.TestCase):
    def test_check_creates_the_database_when_it_is_missing_and_is_repeatable(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "new_folder" / "gym.db"                    # not even the folder exists
            first = run_check(database)
            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
            self.assertIn("creating it with sample data", first.stdout)
            self.assertIn("Everything is ready", first.stdout)
            self.assertTrue(database.exists())
            size = database.stat().st_size
            second = run_check(database)
            self.assertEqual(second.returncode, 0)
            self.assertNotIn("creating it", second.stdout)                         # existing data is never overwritten
            self.assertEqual(database.stat().st_size, size)

    def test_a_damaged_database_gives_a_clear_message_not_a_crash(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "gym.db"
            database.write_bytes(b"this is not a database")
            result = run_check(database)
            self.assertEqual(result.returncode, 1)
            self.assertIn("[ERROR] The database could not be opened", result.stdout)
            self.assertNotIn("Traceback", result.stdout + result.stderr)
            self.assertEqual(database.read_bytes(), b"this is not a database")     # the damaged file is left untouched

    def test_port_check(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            port = server.getsockname()[1]
            self.assertTrue(run.port_in_use("127.0.0.1", port))
        self.assertFalse(run.port_in_use("127.0.0.1", port))

    def test_server_is_only_bound_to_localhost(self):
        self.assertEqual(run.Config.HOST, "127.0.0.1")
        source = (ROOT / "run.py").read_text()
        self.assertNotIn("0.0.0.0", source)

    def test_start_script_has_valid_syntax_and_the_same_steps(self):
        script = ROOT / "start.sh"
        self.assertTrue(os.access(script, os.X_OK))
        self.assertEqual(subprocess.run(["bash", "-n", str(script)]).returncode, 0)
        text = script.read_text()
        for needed in ("-m venv", "pip install", "run.py --check", "run.py --open-browser", "--find-links"):
            self.assertIn(needed, text)

    def test_readme_documents_what_the_evaluator_needs(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        for needed in ("start.bat", "Admin@123", "Staff@123", "admin", "sara.staff", "127.0.0.1:5000", "instance/gym.db",
                       "reset_sample_data.bat", "Python 3.10", "Add python.exe to PATH", "Troubleshooting", "Offline installation"):
            self.assertIn(needed, text, f"README is missing: {needed}")

    def test_documented_accounts_really_exist(self):
        from scripts.seed_database import USERS
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for username, password, _, role in USERS:
            self.assertIn(f"`{username}`", readme)
            self.assertIn(f"`{password}`", readme)


if __name__ == "__main__":
    unittest.main()
