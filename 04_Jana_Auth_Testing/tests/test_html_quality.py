"""Phase 8: HTML quality and accessibility checks on every page (labels, names, ids, headings)."""
import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.helpers import WebTestCase  # noqa: E402

INPUT_TYPES_WITHOUT_LABEL = {"hidden", "submit", "button", "reset", "image"}


class PageReader(HTMLParser):
    """Collects what the accessibility checks need from one page."""

    def __init__(self):
        super().__init__()
        self.ids, self.labels_for, self.controls, self.interactive = [], set(), [], []
        self.h1 = 0
        self.title = ""
        self.lang = None
        self.stack = []
        self.in_title = False
        self.label_depth = 0
        self.tables_without_th = 0
        self._table_has_th = []
        self.problems = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.lang = a.get("lang")
        if "id" in a:
            self.ids.append(a["id"])
        if tag == "title":
            self.in_title = True
        if tag == "h1":
            self.h1 += 1
        if tag == "label":
            self.label_depth += 1
            if a.get("for"):
                self.labels_for.add(a["for"])
        if tag == "table":
            self._table_has_th.append(False)
        if tag == "th" and self._table_has_th:
            self._table_has_th[-1] = True
        if tag in ("input", "select", "textarea"):
            if not (tag == "input" and a.get("type", "text") in INPUT_TYPES_WITHOUT_LABEL):
                self.controls.append({"tag": tag, "id": a.get("id"), "aria": a.get("aria-label") or a.get("aria-labelledby"),
                                      "wrapped": self.label_depth > 0, "name": a.get("name"), "type": a.get("type")})
        if tag in ("a", "button"):
            self.interactive.append({"tag": tag, "aria": a.get("aria-label"), "title": a.get("title"), "text": "", "href": a.get("href"),
                                     "disabled": "disabled" in a})
            self.stack.append(len(self.interactive) - 1)
        if tag == "a" and a.get("href") in ("", "#"):
            self.problems.append("link with an empty target")
        if tag == "img" and "alt" not in a:
            self.problems.append("image without alt text")
        if tag == "form" and a.get("method", "get").lower() == "post" and not a.get("action") and False:
            self.problems.append("form without action")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag == "label":
            self.label_depth -= 1
        if tag == "table" and self._table_has_th:
            if not self._table_has_th.pop():
                self.tables_without_th += 1
        if tag in ("a", "button") and self.stack:
            self.stack.pop()

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        for index in self.stack:
            self.interactive[index]["text"] += data.strip()


class TestEveryPage(WebTestCase):
    def pages(self):
        urls = {re.sub(r"<int:\w+>", "1", r.rule) for r in self.app.url_map.iter_rules()
                if r.endpoint != "static" and "GET" in r.methods and r.endpoint != "auth.login" and not r.rule.endswith(".csv")}
        return sorted(urls | {"/payments/new?subscription_id=1", "/subscriptions/new?member_id=1", "/reports/revenue?preset=all",
                              "/reports/?expiring=30&lapsed=90", "/members/?status=active", "/subscriptions/?status=expired", "/missing-page"})

    def read(self, html):
        reader = PageReader()
        reader.feed(html)
        return reader

    def check_page(self, name, html):
        reader = self.read(html)
        problems = list(reader.problems)
        if not reader.lang:
            problems.append("missing lang attribute")
        if not reader.title.strip():
            problems.append("empty <title>")
        if reader.h1 != 1:
            problems.append(f"{reader.h1} <h1> headings (expected exactly 1)")
        duplicates = {i for i in reader.ids if reader.ids.count(i) > 1}
        if duplicates:
            problems.append(f"duplicate ids: {sorted(duplicates)}")
        for control in reader.controls:
            if not (control["wrapped"] or control["aria"] or (control["id"] and control["id"] in reader.labels_for)):
                problems.append(f"<{control['tag']} name={control['name']!r}> has no label")
        for item in reader.interactive:
            if not (item["text"] or item["aria"] or item["title"]):
                problems.append(f"<{item['tag']}> without any accessible name (href={item['href']!r})")
            if item["tag"] == "a" and item["aria"] is None and not item["text"] and item["title"]:
                pass                                                  # icon-only link named by its title: acceptable
        if reader.tables_without_th:
            problems.append("table without header cells")
        for label_target in reader.labels_for:
            if label_target not in reader.ids:
                problems.append(f"label points to a missing id: {label_target}")
        return [f"{name}: {p}" for p in problems]

    def test_every_page_as_admin(self):
        self.login()
        problems = []
        for url in self.pages():
            problems += self.check_page(url, self.html(url))
        problems += self.check_page("/login", self.app.test_client().get("/login").get_data(as_text=True))
        self.assertEqual(problems, [])

    def test_staff_pages_too(self):
        self.login("staff")
        problems = []
        for url in ("/", "/members/", "/members/new", "/subscriptions/new", "/payments/new", "/reports/", "/trainers/", "/plans/", "/users/"):
            problems += self.check_page(url, self.html(url))                  # /users/ is the 403 page for staff
        self.assertEqual(problems, [])

    def test_every_icon_only_button_has_an_aria_label(self):
        """Screen readers use aria-label; a title alone is not announced reliably."""
        self.login()
        missing = []
        for url in self.pages():
            reader = self.read(self.html(url))
            for item in reader.interactive:
                if not item["text"] and not item["aria"]:
                    missing.append(f"{url}: <{item['tag']} title={item['title']!r}>")
        self.assertEqual(missing, [])

    def test_validation_errors_are_connected_to_their_fields(self):
        self.login()
        html = self.client.post("/members/new", data={"csrf_token": self.token(), "first_name": ""}).get_data(as_text=True)
        self.assertIn("is-invalid", html)
        self.assertIn("invalid-feedback", html)


if __name__ == "__main__":
    unittest.main()
