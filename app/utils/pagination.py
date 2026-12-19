"""Splitting long lists into pages."""
import math


def paginate(total, page, per_page):
    """Work out which rows belong to the requested page.

    A bad page number (text, 0, too large) is corrected instead of failing.
    """
    pages = max(1, math.ceil(total / per_page))
    try:
        page = int(page)
    except (TypeError, ValueError):
        page = 1
    page = min(max(page, 1), pages)
    offset = (page - 1) * per_page
    return {
        "page": page, "pages": pages, "per_page": per_page, "total": total, "offset": offset,
        "first": offset + 1 if total else 0, "last": min(offset + per_page, total),
    }
