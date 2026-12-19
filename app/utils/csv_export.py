"""Building CSV downloads that open correctly in Excel and are safe to open."""
import csv
import io

from flask import Response

FORMULA_START = ("=", "@", "\t", "\r")


def safe_cell(value):
    """Protect against "CSV injection".

    A text cell starting with =, +, - or @ could be run as a formula when the file is
    opened in Excel. We put an apostrophe in front of such text. Numbers and phone-like
    values such as +201012345678 or -5 are left alone.
    """
    if not isinstance(value, str) or not value:
        return value
    if value.startswith(FORMULA_START):
        return "'" + value
    if value[0] in "+-" and len(value) > 1 and not (value[1].isdigit() or value[1] in ". "):
        return "'" + value
    return value


def csv_response(filename, header, rows):
    """A downloadable CSV. UTF-8 with a BOM, so Excel shows Arabic and other letters correctly."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow([safe_cell(cell) for cell in row])
    response = Response("\ufeff" + buffer.getvalue(), mimetype="text/csv")
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    return response
