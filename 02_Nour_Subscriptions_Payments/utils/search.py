"""Helpers for building search queries."""
import re

from app.utils.validators import to_ascii_digits


def like_pattern(text):
    """Turn user text into a LIKE pattern, treating % and _ as ordinary characters."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def member_search_condition(query, params, prefix=""):
    """SQL condition matching a member by name, phone or membership ID.

    `params` receives the named parameters used by the condition.
    `prefix` is the table alias, e.g. "m." when members is joined as "m".
    Phone matching ignores spaces/dashes, but only when the text LOOKS like a
    phone number (digits and separators only), so "' OR 1=1" is never turned
    into a search for "11".
    """
    query = to_ascii_digits(query)
    params["like"] = like_pattern(query)
    clause = (f"({prefix}first_name || ' ' || {prefix}last_name LIKE :like ESCAPE '\\' "
              f"OR {prefix}member_code LIKE :like ESCAPE '\\' OR {prefix}phone LIKE :like ESCAPE '\\'")
    if re.fullmatch(r"[0-9\s\-+().]+", query):
        digits = re.sub(r"[^0-9+]", "", query)
        if digits:
            params["phone_like"] = like_pattern(digits)
            clause += f" OR {prefix}phone LIKE :phone_like ESCAPE '\\'"
    return clause + ")"
