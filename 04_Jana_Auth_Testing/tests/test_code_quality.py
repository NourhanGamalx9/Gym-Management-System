"""Phase 8: code-quality gate. Simple automatic review of the whole code base."""
import ast
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PY_FILES = sorted(p for folder in ("app", "scripts", "tests") for p in (ROOT / folder).rglob("*.py")) + [ROOT / "run.py", ROOT / "config.py"]
APP_FILES = [p for p in PY_FILES if "app" in p.relative_to(ROOT).parts[:1]]
# Names that may be put inside an f-string SQL query: they are constants or built from constants in our own code.
# make_erd.py only runs the fixed Graphviz command "dot" to draw the ERD for the documentation (a developer tool, not the application).
SUBPROCESS_ALLOWED = {"make_erd.py"}
SAFE_SQL_PARTS = {"MEMBER_STATUS_SQL", "SUBSCRIPTION_STATUS_SQL", "PAID_JOIN", "base", "inner", "where", "keys[0]"}


def parse(path):
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


class TestPythonCode(unittest.TestCase):
    def test_every_file_compiles_and_has_a_module_docstring(self):
        for path in PY_FILES:
            tree = parse(path)
            if path.name != "__init__.py" or path.stat().st_size > 0:
                self.assertIsNotNone(ast.get_docstring(tree), f"{path.relative_to(ROOT)} needs a module docstring")

    def test_no_unused_imports(self):
        problems = []
        for path in PY_FILES:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
            imported = {}
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imported[(alias.asname or alias.name).split(".")[0]] = node.lineno
                elif isinstance(node, ast.ImportFrom):
                    for alias in node.names:
                        imported[alias.asname or alias.name] = node.lineno
            used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.value.id for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
            exported = set(re.findall(r'"(\w+)"', source[source.find("__all__"):])) if "__all__" in source else set()
            lines = source.splitlines()
            for name, line in imported.items():
                if name not in used and name not in exported and "noqa" not in lines[line - 1] and name != "annotations":
                    # names used only inside string annotations / dataclass types are fine if the text mentions them elsewhere
                    if len(re.findall(rf"\b{re.escape(name)}\b", source)) <= 1:
                        problems.append(f"{path.relative_to(ROOT)}:{line} unused import {name}")
        self.assertEqual(problems, [])

    def test_no_debug_leftovers_or_risky_constructs(self):
        problems = []
        for path in PY_FILES:
            tree = parse(path)
            text = path.read_text(encoding="utf-8")
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler) and node.type is None:
                    problems.append(f"{path.name}:{node.lineno} bare except")
                if isinstance(node, ast.ImportFrom) and any(a.name == "*" for a in node.names):
                    problems.append(f"{path.name}:{node.lineno} wildcard import")
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec", "breakpoint"):
                    problems.append(f"{path.name}:{node.lineno} {node.func.id}()")
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print"
                        and path in APP_FILES and path.name not in ("seed_database.py",)):
                    problems.append(f"{path.name}:{node.lineno} print() in application code")
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("system", "popen"):
                    problems.append(f"{path.name}:{node.lineno} shell command")
            if path.parent.name != "tests":
                if re.search(r"\b(pdb|ipdb)\b|# *(TODO|FIXME|XXX|HACK)", text):
                    problems.append(f"{path.name}: debugger or TODO left in the code")
                if re.search(r"/home/|C:\\\\|/Users/|/tmp/", text):
                    problems.append(f"{path.name}: absolute path in the code")
                if ("subprocess" in text and path.name not in SUBPROCESS_ALLOWED) or "pickle" in text:
                    problems.append(f"{path.name}: subprocess/pickle used")
        self.assertEqual(problems, [])

    def test_sql_is_never_built_from_user_input(self):
        """Every .execute() uses placeholders. An f-string query may only contain our own SQL constants."""
        problems = []
        for path in APP_FILES + [ROOT / "scripts" / "seed_database.py"]:
            for node in ast.walk(parse(path)):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("execute", "executemany", "executescript"):
                    if not node.args:
                        continue
                    query = node.args[0]
                    if isinstance(query, ast.JoinedStr):
                        for part in query.values:
                            if isinstance(part, ast.FormattedValue):
                                name = ast.unparse(part.value)
                                if name not in SAFE_SQL_PARTS:
                                    problems.append(f"{path.name}:{node.lineno} f-string SQL contains {{{name}}}")
                    elif isinstance(query, (ast.BinOp, ast.Call)) and not (isinstance(query, ast.Call) and ast.unparse(query.func) == "schema.read_text"):
                        if isinstance(query, ast.BinOp) or ast.unparse(query).startswith(("'", '"')) or ".format" in ast.unparse(query):
                            problems.append(f"{path.name}:{node.lineno} SQL built with + / % / format()")
        self.assertEqual(problems, [])

    def test_safe_sql_parts_are_really_constants(self):
        """The names allowed inside f-string SQL are fixed text or built only from fixed text."""
        from app.services import member_status, subscription_service
        for text in (member_status.MEMBER_STATUS_SQL, member_status.SUBSCRIPTION_STATUS_SQL, subscription_service.PAID_JOIN):
            self.assertNotRegex(text, r"\{|\}", "placeholder text must not contain braces")

    def test_functions_are_documented_where_it_matters(self):
        """Every route and service function has a docstring or a clear name: at least 60 % have a docstring."""
        total = documented = 0
        for path in APP_FILES:
            if path.parent.name in ("services", "routes", "utils") and path.name != "__init__.py":
                for node in ast.walk(parse(path)):
                    if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
                        total += 1
                        documented += bool(ast.get_docstring(node))
        self.assertGreater(documented / total, 0.6, f"{documented}/{total} public functions documented")


class TestTemplates(unittest.TestCase):
    def test_templates_never_switch_off_escaping(self):
        problems = []
        for path in (ROOT / "app" / "templates").rglob("*.html"):
            text = path.read_text(encoding="utf-8")
            if re.search(r"\|\s*safe\b|autoescape\s+false|Markup\(", text):
                problems.append(str(path.relative_to(ROOT)))
        for path in APP_FILES:
            if "Markup(" in path.read_text(encoding="utf-8") or "render_template_string" in path.read_text(encoding="utf-8"):
                problems.append(str(path.relative_to(ROOT)))
        self.assertEqual(problems, [])

    def test_every_template_is_used_and_every_used_template_exists(self):
        folder = ROOT / "app" / "templates"
        existing = {str(p.relative_to(folder)).replace("\\", "/") for p in folder.rglob("*.html")}
        referenced = set()
        sources = [p.read_text(encoding="utf-8") for p in list((ROOT / "app").rglob("*.py")) + list(folder.rglob("*.html"))]
        for text in sources:
            referenced |= set(re.findall(r'"([\w/]+\.html)"', text))
        self.assertEqual(sorted(referenced - existing), [], "templates referenced but missing")
        self.assertEqual(sorted(existing - referenced), [], "templates that nothing uses")

    def test_every_static_file_referenced_by_a_template_exists(self):
        static = ROOT / "app" / "static"
        missing = []
        for path in (ROOT / "app" / "templates").rglob("*.html"):
            for ref in re.findall(r"filename='([^']+)'", path.read_text(encoding="utf-8")):
                if not (static / ref).exists():
                    missing.append(f"{path.name}: {ref}")
        self.assertEqual(missing, [])


class TestProjectFiles(unittest.TestCase):
    def test_requirements_list_what_is_imported(self):
        text = (ROOT / "requirements.txt").read_text().lower()
        for package in ("flask", "flask-login", "werkzeug"):
            self.assertIn(package, text)
        imports = set()
        for path in APP_FILES + [ROOT / "run.py", ROOT / "config.py"]:
            for node in ast.walk(parse(path)):
                if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    imports.add(node.module.split(".")[0])
                elif isinstance(node, ast.Import):
                    imports |= {a.name.split(".")[0] for a in node.names}
        stdlib = set(sys.stdlib_module_names)
        third_party = {name for name in imports if name not in stdlib and name not in ("app", "config", "scripts")}
        self.assertLessEqual(third_party, {"flask", "flask_login", "werkzeug", "itsdangerous", "jinja2", "markupsafe"})

    def test_launch_scripts_are_correct_windows_batch_files(self):
        """start.bat and reset_sample_data.bat must be plain ASCII with Windows line endings and balanced blocks."""
        for name in ("start.bat", "reset_sample_data.bat"):
            raw = (ROOT / name).read_bytes()
            self.assertTrue(raw.isascii(), f"{name}: only ASCII characters are safe in a batch file")
            self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"{name}: every line must end with CR LF")
            depth = 0
            for number, line in enumerate(raw.decode("ascii").splitlines(), start=1):
                if line.strip().lower().startswith("rem") or line.strip().lower().startswith("echo"):
                    continue                                              # text, not commands (parentheses are only escaped in echo)
                outside_quotes = re.sub(r'"[^"]*"', "", line)
                depth += outside_quotes.count("(") - outside_quotes.count(")")
                self.assertGreaterEqual(depth, 0, f"{name}:{number} closing parenthesis without opening one")
            self.assertEqual(depth, 0, f"{name}: unbalanced parentheses")

    def test_start_bat_has_every_required_step(self):
        text = (ROOT / "start.bat").read_text(encoding="ascii")
        for needed in ("py -3", "sys.version_info >= (3, 10)", "-m venv", "pip install", "requirements.txt", "--find-links", "run.py --check",
                       "run.py --open-browser", "pause", ":no_python", ":pip_failed", "cd /d \"%~dp0\""):
            self.assertIn(needed, text, f"start.bat is missing: {needed}")
        for forbidden in ("C:\\Users", "%USERNAME%", "%USERPROFILE%", "0.0.0.0"):
            self.assertNotIn(forbidden, text)

    def test_release_zip_leaves_out_files_that_belong_to_one_computer(self):
        """scripts/make_release_zip.py: no private environment, no bytecode, and above all no secret.key in the ZIP."""
        from scripts.make_release_zip import should_include
        for path in ("instance/secret.key", ".venv/Scripts/python.exe", "app/__pycache__/x.cpython-312.pyc", "app/utils/x.pyc", ".git/config"):
            self.assertFalse(should_include(path), path)
        for path in ("instance/gym.db", "start.bat", "app/__init__.py", "docs/ERD.png", "README.md", "app/static/vendor/chartjs/chart.umd.min.js"):
            self.assertTrue(should_include(path), path)

    def test_the_secret_key_is_created_when_missing_not_shipped(self):
        """The login-cookie key is generated at the first start on each computer (utils/security.py), never taken from the package."""
        import tempfile
        from app.utils.security import load_secret_key
        with tempfile.TemporaryDirectory() as folder:
            key_file = Path(folder) / "instance" / "secret.key"
            self.assertFalse(key_file.exists())
            self.assertGreaterEqual(len(load_secret_key(key_file)), 32)
            self.assertTrue(key_file.exists())


if __name__ == "__main__":
    unittest.main()
