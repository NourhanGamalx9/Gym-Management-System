"""Unit tests for the input validators."""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.utils import validators as v  # noqa: E402
from app.utils.formatting import duration_text  # noqa: E402
from app.utils.pagination import paginate  # noqa: E402

TODAY = date(2026, 11, 29)


class TestNames(unittest.TestCase):
    def test_valid_names(self):
        for name in ("Ahmed", "El-Sayed", "O'Brien", "Mary Ann", "Jr.", "محمد", "  Nour   Ali  "):
            self.assertIsNone(v.check_person_name(name, "Name")[1], name)

    def test_name_spacing_is_cleaned(self):
        self.assertEqual(v.check_person_name("  Nour   Ali  ", "Name")[0], "Nour Ali")

    def test_invalid_names(self):
        for name in ("", "   ", "Ahmed2", "A@b", "<script>", "123", "-", "x" * 51):
            self.assertIsNotNone(v.check_person_name(name, "Name")[1], repr(name))

    def test_required_text(self):
        self.assertEqual(v.check_required_text("  CrossFit  ", "Field", 20), ("CrossFit", None))
        self.assertIsNotNone(v.check_required_text("", "Field", 20)[1])
        self.assertIsNotNone(v.check_required_text("x" * 21, "Field", 20)[1])

    def test_optional_text(self):
        self.assertEqual(v.check_optional_text("   ", "Notes", 10), (None, None))
        self.assertEqual(v.check_optional_text(None, "Notes", 10), (None, None))
        self.assertIsNotNone(v.check_optional_text("x" * 11, "Notes", 10)[1])


class TestPhoneAndEmail(unittest.TestCase):
    def test_phone_is_normalised(self):
        for raw in ("01012345678", "010 1234 5678", "010-1234-5678", "(010) 1234.5678"):
            self.assertEqual(v.check_phone(raw), ("01012345678", None), raw)
        self.assertEqual(v.check_phone("+201012345678")[0], "+201012345678")

    def test_bad_phones(self):
        for raw in ("", "abc", "12345", "0101234567890123456", "010+1234567", "0101234abcd", "++201012345678"):
            self.assertIsNotNone(v.check_phone(raw)[1], raw)

    def test_email(self):
        self.assertEqual(v.check_optional_email("  Ali@Example.COM "), ("ali@example.com", None))
        self.assertEqual(v.check_optional_email(""), (None, None))
        for bad in ("ali", "ali@", "@example.com", "ali@example", "a li@example.com", "ali@@example.com"):
            self.assertIsNotNone(v.check_optional_email(bad)[1], bad)
        self.assertIsNotNone(v.check_optional_email("a" * 95 + "@x.com")[1])


class TestDatesAndChoices(unittest.TestCase):
    def test_dates(self):
        self.assertEqual(v.check_date("2026-02-28", "Date", today=TODAY), ("2026-02-28", None))
        for bad in ("2026-02-30", "28-02-2026", "2026/02/28", "abc", "2026-13-01"):
            self.assertIsNotNone(v.check_date(bad, "Date", today=TODAY)[1], bad)
        self.assertIsNotNone(v.check_date("", "Date", today=TODAY)[1])
        self.assertEqual(v.check_date("", "Date", required=False), (None, None))

    def test_future_dates(self):
        self.assertIsNotNone(v.check_date("2026-11-30", "Date", today=TODAY)[1])
        self.assertIsNone(v.check_date("2026-11-29", "Date", today=TODAY)[1])
        self.assertIsNone(v.check_date("2030-01-01", "Date", allow_future=True)[1])

    def test_birth_date_age_limits(self):
        self.assertIsNone(v.check_birth_date("1990-05-01", TODAY)[1])
        self.assertEqual(v.check_birth_date("", TODAY), (None, None))
        self.assertIsNotNone(v.check_birth_date("2020-01-01", TODAY)[1])        # age 6
        self.assertIsNotNone(v.check_birth_date("1900-01-01", TODAY)[1])        # age 126
        self.assertIsNone(v.check_birth_date("2014-11-29", TODAY)[1])           # exactly 12 today
        self.assertIsNotNone(v.check_birth_date("2014-11-30", TODAY)[1])        # turns 12 tomorrow

    def test_choice(self):
        self.assertEqual(v.check_choice("MALE", "Gender", ("male", "female")), ("male", None))
        self.assertIsNotNone(v.check_choice("x", "Gender", ("male", "female"))[1])
        self.assertIsNotNone(v.check_choice("", "Gender", ("male", "female"))[1])


class TestNumbers(unittest.TestCase):
    def test_integer(self):
        self.assertEqual(v.check_integer("30", "Days", 1, 1095), (30, None))
        for bad in ("", "abc", "0", "-5", "1096", "3.5", "1e3", "99999999999"):
            self.assertIsNotNone(v.check_integer(bad, "Days", 1, 1095)[1], bad)

    def test_money(self):
        self.assertEqual(v.check_money("400", "Price"), (400.0, None))
        self.assertEqual(v.check_money("1,050.50", "Price"), (1050.5, None))
        for bad in ("", "0", "0.00", "-5", "abc", "1.234", "1e5", "10000000", "5.", ".5", "NaN", "inf"):
            self.assertIsNotNone(v.check_money(bad, "Price")[1], bad)


class TestHelpers(unittest.TestCase):
    def test_pagination(self):
        self.assertEqual(paginate(40, 1, 15)["pages"], 3)
        self.assertEqual(paginate(40, 3, 15)["first"], 31)
        self.assertEqual(paginate(40, 3, 15)["last"], 40)
        self.assertEqual(paginate(0, 1, 15), {"page": 1, "pages": 1, "per_page": 15, "total": 0, "offset": 0, "first": 0, "last": 0})
        for bad_page, expected in (("abc", 1), (None, 1), (0, 1), (-4, 1), (999, 3), ("2", 2)):
            self.assertEqual(paginate(40, bad_page, 15)["page"], expected, bad_page)

    def test_duration_text(self):
        self.assertEqual(duration_text(30), "30 days (1 month)")
        self.assertEqual(duration_text(90), "90 days (3 months)")
        self.assertEqual(duration_text(365), "365 days (1 year)")
        self.assertEqual(duration_text(730), "730 days (2 years)")
        self.assertEqual(duration_text(45), "45 days")
        self.assertEqual(duration_text(7), "7 days")


if __name__ == "__main__":
    unittest.main()
