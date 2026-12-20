"""Phase 9: the required documentation deliverables exist and contain what the course asks for."""
import re
import shutil
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
sys.path.insert(0, str(ROOT))

TEAM = [("Nourhan Gamal Mohamed", "25101862", "29"), ("Nour Khaled Abdelhameed", "25101748", "29"),
        ("Heba Elsayed Eid", "25101316", "30"), ("Jana Mohamed Adly Hassanein", "25101381", "9")]
SECTIONS = ["Project Overview", "Running the System and Default Test Accounts", "System Architecture", "Database Design", "Functional Description",
            "Search, Filtering, Reports and Charts", "Security and Data Validation", "Team Roles and Assigned Coding Tasks", "AI Tools Usage",
            "Testing and Quality Assurance", "Requirements Compliance Checklist", "User Guide", "Limitations and Future Work",
            "Permission Matrix", "Demo Plan"]


def docx_text():
    with zipfile.ZipFile(DOCS / "Gym_Management_System_Documentation.docx") as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", xml.replace("</w:p>", " ")))


class TestDeliverables(unittest.TestCase):
    def test_all_required_files_exist(self):
        for name in ("Gym_Management_System_Documentation.docx", "Gym_Management_System_Documentation.pdf", "ERD.png", "ERD.svg",
                     "PERMISSIONS.md", "DEMO_PLAN.md", "AI_USAGE.md", "CODE_GUIDE.md"):
            self.assertTrue((DOCS / name).exists() and (DOCS / name).stat().st_size > 1000, name)
        for name in ("README.md", "start.bat", "reset_sample_data.bat", "start.sh", "requirements.txt", "PROJECT_PROGRESS.md"):
            self.assertTrue((ROOT / name).exists(), name)
        self.assertTrue((ROOT / "instance" / "gym.db").exists(), "the database with sample data must be delivered")

    def test_word_document_contains_the_required_course_items(self):
        text = docx_text()
        for name, edu_id, section in TEAM:
            self.assertIn(name, text)
            self.assertIn(edu_id, text)
        for heading in SECTIONS:
            self.assertIn(heading, text, f"missing section: {heading}")
        self.assertIn("python course project", text.lower())
        for needed in ("Gym Management System", "Edu ID", "Practical Section", "Admin@123", "Staff@123", "sara.staff",
                       "AI Tools Usage", "Claude", "Assigned coding tasks", "Entity Relationship Diagram", "PRIMARY KEY", "FOREIGN KEY"):
            self.assertIn(needed, text, needed)

    def test_every_table_of_the_schema_is_described_in_the_documentation(self):
        text = docx_text()
        schema = (ROOT / "app" / "schema.sql").read_text()
        for table in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", schema):
            self.assertIn(table, text, table)
        for column in ("price_at_purchase", "member_code", "received_by", "password_hash"):
            self.assertIn(column, text)

    def test_the_number_of_tests_quoted_in_the_documentation_is_the_real_number(self):
        loader = unittest.TestLoader()
        total = sum(loader.loadTestsFromName(f"tests.{p.stem}").countTestCases() for p in (ROOT / "tests").glob("test_*.py"))
        self.assertIn(f"{total} automated tests", docx_text())

    def test_documented_credentials_match_the_seed_script(self):
        from scripts.seed_database import USERS
        text = docx_text()
        for username, password, _, _ in USERS:
            self.assertIn(username, text)
            self.assertIn(password, text)

    @unittest.skipUnless(shutil.which("pdftotext"), "pdftotext not installed")
    def test_pdf_matches_the_word_document(self):
        pdf = subprocess.run(["pdftotext", str(DOCS / "Gym_Management_System_Documentation.pdf"), "-"], capture_output=True, text=True).stdout
        flat = re.sub(r"\s+", " ", pdf)
        for name, edu_id, _ in TEAM:
            self.assertIn(name, flat)
            self.assertIn(edu_id, flat)
        self.assertIn("Admin@123", flat)

    def test_permission_doc_is_current(self):
        from tests.permission_matrix import MATRIX
        text = (DOCS / "PERMISSIONS.md").read_text(encoding="utf-8")
        self.assertEqual(text.count("| GET |") + text.count("| POST |"), len(MATRIX))

    def test_erd_is_generated_from_the_current_schema(self):
        dot = (DOCS / "ERD.dot").read_text()
        schema = (ROOT / "app" / "schema.sql").read_text()
        for table in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", schema):
            self.assertIn(f"{table} [label=", dot)


if __name__ == "__main__":
    unittest.main()
