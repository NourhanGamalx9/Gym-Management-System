"""Input cleaning and validation helpers.

Each check_* function returns a pair:  (clean_value, None)  when the input is
fine, or  (None, "error message")  when it is not. The services collect the
messages per field and the forms show them under the field.
"""
import re
from datetime import date

from app.utils.dates import parse_date

NAME_EXTRA_CHARACTERS = " -'."
ID_PATTERN = re.compile(r"[0-9]{1,18}")      # a database id: ASCII digits only, and small enough for SQLite
# Arabic-Indic (٠-٩) and Persian (۰-۹) digits are typed by many users; treat them as 0-9.
DIGIT_TRANSLATION = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
PHONE_SEPARATORS = re.compile(r"[ \-().]")


def clean_text(value):
    """Return the value as a stripped string ('' if missing)."""
    return (value or "").strip()


def to_ascii_digits(text):
    """'٠١٠١٢٣٤٥٦٧٨' -> '01012345678' (so numbers typed with Arabic digits work everywhere)."""
    return (text or "").translate(DIGIT_TRANSLATION)


def parse_id(value):
    """Turn text from a form or URL into a database id, or None.

    Only plain digits 0-9 are accepted and the number must fit in SQLite's integer: this
    keeps odd input such as '²', '٣' or '99999999999999999999' away from the database.
    """
    text = clean_text(value) if isinstance(value, str) else ""
    return int(text) if ID_PATTERN.fullmatch(text) else None


def check_person_name(value, label, max_length=50):
    """Letters (any language), spaces, hyphens, apostrophes and dots only."""
    value = " ".join(clean_text(value).split())  # also collapses repeated spaces
    if not value:
        return None, f"{label} is required."
    if len(value) > max_length:
        return None, f"{label} must be at most {max_length} characters."
    if not any(ch.isalpha() for ch in value) or not all(ch.isalpha() or ch in NAME_EXTRA_CHARACTERS for ch in value):
        return None, f"{label} may contain only letters, spaces, hyphens and apostrophes."
    return value, None


def check_required_text(value, label, max_length):
    """Required free text with a maximum length; repeated spaces are collapsed."""
    value = " ".join(clean_text(value).split())
    if not value:
        return None, f"{label} is required."
    if len(value) > max_length:
        return None, f"{label} must be at most {max_length} characters."
    return value, None


def check_optional_text(value, label, max_length):
    """Optional free text. Empty input becomes None (stored as NULL)."""
    value = clean_text(value)
    if len(value) > max_length:
        return None, f"{label} must be at most {max_length} characters."
    return (value or None), None


def check_phone(value):
    """Keep digits (and an optional leading +). 01012345678, 010 1234 5678 and
    010-1234-5678 are all stored as 01012345678."""
    raw = clean_text(value)
    if not raw:
        return None, "Phone number is required."
    digits = PHONE_SEPARATORS.sub("", to_ascii_digits(raw))
    if not re.fullmatch(r"\+?[0-9]{7,15}", digits):
        return None, "Enter a valid phone number (7 to 15 digits, for example 01012345678)."
    return digits, None


def check_optional_email(value, max_length=100):
    """Optional email address; empty input becomes None."""
    value = clean_text(value).lower()
    if not value:
        return None, None
    if len(value) > max_length:
        return None, f"Email must be at most {max_length} characters."
    if not EMAIL_PATTERN.match(value):
        return None, "Enter a valid email address, for example name@example.com."
    return value, None


def check_choice(value, label, choices):
    """The value must be one of the allowed choices."""
    value = clean_text(value).lower()
    if value not in choices:
        return None, f"Please choose a valid {label.lower()}."
    return value, None


def check_date(value, label, required=True, allow_future=False, today=None):
    """Valid calendar date written as YYYY-MM-DD."""
    text = clean_text(value)
    if not text:
        return (None, f"{label} is required.") if required else (None, None)
    parsed = parse_date(text)
    if parsed is None:
        return None, f"{label} must be a valid date (YYYY-MM-DD)."
    if not allow_future and parsed > (today or date.today()):
        return None, f"{label} cannot be in the future."
    return parsed.isoformat(), None


def check_birth_date(value, today=None, min_age=12, max_age=100):
    """Optional date of birth; the member must be between min_age and max_age."""
    today = today or date.today()
    iso, error = check_date(value, "Date of birth", required=False, today=today)
    if error or iso is None:
        return iso, error
    born = date.fromisoformat(iso)
    age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    if age < min_age or age > max_age:
        return None, f"Date of birth must give an age between {min_age} and {max_age} years."
    return iso, None


def check_integer(value, label, minimum, maximum):
    """Whole number between minimum and maximum (Arabic digits accepted)."""
    text = to_ascii_digits(clean_text(value))
    if not text:
        return None, f"{label} is required."
    if not re.fullmatch(r"[0-9]{1,9}", text):
        return None, f"{label} must be a whole number."
    number = int(text)
    if not minimum <= number <= maximum:
        return None, f"{label} must be between {minimum:,} and {maximum:,}."
    return number, None


def check_money(value, label, maximum=1_000_000):
    """Positive amount with at most 2 decimals, e.g. 400 or 1050.50."""
    text = to_ascii_digits(clean_text(value)).replace(",", "")
    if not text:
        return None, f"{label} is required."
    if not re.fullmatch(r"[0-9]{1,9}(\.[0-9]{1,2})?", text):
        return None, f"{label} must be a number with at most 2 decimals (for example 400 or 1050.50)."
    amount = float(text)
    if amount <= 0:
        return None, f"{label} must be greater than zero."
    if amount > maximum:
        return None, f"{label} cannot be more than {maximum:,}."
    return amount, None


USERNAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{2,29}")
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
COMMON_PASSWORDS = {"password", "password1", "12345678", "123456789", "1234567890", "qwerty123", "11111111",
                    "iloveyou", "admin123", "welcome1", "letmein1", "abc12345"}


def check_username(value):
    """3-30 characters: letters, digits, dot, underscore, hyphen; starts with a letter or digit."""
    value = clean_text(value)
    if not USERNAME_PATTERN.fullmatch(value):
        return None, "Username must be 3-30 characters: letters, digits, dots, hyphens or underscores (no spaces)."
    return value, None


def check_new_password(value, username=""):
    """Password rules for NEW passwords (login only compares, it does not apply these rules)."""
    value = value or ""
    if len(value) < MIN_PASSWORD_LENGTH:
        return None, f"The password must have at least {MIN_PASSWORD_LENGTH} characters."
    if len(value) > MAX_PASSWORD_LENGTH:
        return None, f"The password must have at most {MAX_PASSWORD_LENGTH} characters."
    if not any(ch.isalpha() for ch in value) or not any(ch.isdigit() for ch in value):
        return None, "The password must contain at least one letter and one digit."
    if value.lower() in COMMON_PASSWORDS or (username and value.lower() == username.lower()):
        return None, "This password is too easy to guess. Please choose another one."
    return value, None
