"""WHO may use WHAT. The single source of truth for permissions.

tests/test_permissions.py checks this table against every route the application really has,
in both directions: a route missing from the table fails, and so does a route whose real
behaviour differs from the table. docs/PERMISSIONS.md is generated from the same table.
"""
PUBLIC = frozenset({"anonymous", "staff", "admin"})
ANY_USER = frozenset({"staff", "admin"})
ADMIN = frozenset({"admin"})

# (endpoint, HTTP method) -> roles that are allowed
MATRIX = {
    ("auth.login", "GET"): PUBLIC, ("auth.login", "POST"): PUBLIC,
    ("auth.logout", "POST"): ANY_USER,
    ("auth.change_password", "GET"): ANY_USER, ("auth.change_password", "POST"): ANY_USER,
    ("dashboard.index", "GET"): ANY_USER,

    ("members.index", "GET"): ANY_USER, ("members.detail", "GET"): ANY_USER,
    ("members.create", "GET"): ANY_USER, ("members.create", "POST"): ANY_USER,
    ("members.edit", "GET"): ANY_USER, ("members.edit", "POST"): ANY_USER,
    ("members.delete", "POST"): ADMIN,

    ("trainers.index", "GET"): ANY_USER, ("trainers.detail", "GET"): ANY_USER,
    ("trainers.create", "GET"): ADMIN, ("trainers.create", "POST"): ADMIN,
    ("trainers.edit", "GET"): ADMIN, ("trainers.edit", "POST"): ADMIN,
    ("trainers.delete", "POST"): ADMIN,

    ("plans.index", "GET"): ANY_USER,
    ("plans.create", "GET"): ADMIN, ("plans.create", "POST"): ADMIN,
    ("plans.edit", "GET"): ADMIN, ("plans.edit", "POST"): ADMIN,
    ("plans.toggle", "POST"): ADMIN, ("plans.delete", "POST"): ADMIN,

    ("subscriptions.index", "GET"): ANY_USER, ("subscriptions.detail", "GET"): ANY_USER,
    ("subscriptions.create", "GET"): ANY_USER, ("subscriptions.create", "POST"): ANY_USER,
    ("subscriptions.renew", "GET"): ANY_USER, ("subscriptions.renew", "POST"): ANY_USER,
    ("subscriptions.delete", "POST"): ADMIN,

    ("payments.index", "GET"): ANY_USER,
    ("payments.create", "GET"): ANY_USER, ("payments.create", "POST"): ANY_USER,
    ("payments.edit", "GET"): ADMIN, ("payments.edit", "POST"): ADMIN,
    ("payments.delete", "POST"): ADMIN,

    ("reports.index", "GET"): ANY_USER, ("reports.membership_csv", "GET"): ANY_USER,
    ("reports.revenue", "GET"): ADMIN, ("reports.revenue_csv", "GET"): ADMIN,

    ("users.index", "GET"): ADMIN,
    ("users.create", "GET"): ADMIN, ("users.create", "POST"): ADMIN,
    ("users.edit", "GET"): ADMIN, ("users.edit", "POST"): ADMIN,
    ("users.reset_password", "GET"): ADMIN, ("users.reset_password", "POST"): ADMIN,
    ("users.toggle", "POST"): ADMIN,
}

DESCRIPTIONS = {
    "auth": "Login, logout, own password", "dashboard": "Dashboard", "members": "Members", "trainers": "Trainers",
    "plans": "Membership plans", "subscriptions": "Subscriptions", "payments": "Payments", "reports": "Reports", "users": "User accounts",
}


def as_markdown(url_by_endpoint):
    """The matrix as a Markdown table (for the project documentation)."""
    lines = ["| Area | Action | Method | URL | Anonymous | Staff | Admin |", "|---|---|---|---|:-:|:-:|:-:|"]
    for (endpoint, method), roles in MATRIX.items():
        area, action = endpoint.split(".")
        mark = lambda role: "yes" if role in roles else "no"  # noqa: E731
        lines.append(f"| {DESCRIPTIONS[area]} | {action.replace('_', ' ')} | {method} | `{url_by_endpoint.get(endpoint, '')}` "
                     f"| {mark('anonymous')} | {mark('staff')} | {mark('admin')} |")
    return "\n".join(lines) + "\n"
