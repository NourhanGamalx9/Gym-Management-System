"""Sidebar menu definition.

A menu item is shown only if (1) the user's role may see it and (2) its page
really exists. Rule (2) means the menu never contains a dead link: when a
later phase adds the Members blueprint, the "Members" item appears by itself.
"""
from flask import current_app, request
from flask_login import current_user

from app.utils.constants import ROLE_ADMIN, ROLE_STAFF

ALL_ROLES = (ROLE_ADMIN, ROLE_STAFF)

NAV_ITEMS = [
    {"label": "Dashboard", "endpoint": "dashboard.index", "icon": "bi-speedometer2", "roles": ALL_ROLES},
    {"label": "Members", "endpoint": "members.index", "icon": "bi-people-fill", "roles": ALL_ROLES},
    {"label": "Trainers", "endpoint": "trainers.index", "icon": "bi-person-badge", "roles": ALL_ROLES},
    {"label": "Membership Plans", "endpoint": "plans.index", "icon": "bi-card-checklist", "roles": ALL_ROLES},
    {"label": "Subscriptions", "endpoint": "subscriptions.index", "icon": "bi-calendar-check", "roles": ALL_ROLES},
    {"label": "Payments", "endpoint": "payments.index", "icon": "bi-cash-coin", "roles": ALL_ROLES},
    {"label": "Reports", "endpoint": "reports.index", "icon": "bi-bar-chart-line", "roles": ALL_ROLES},
    {"label": "Users", "endpoint": "users.index", "icon": "bi-person-gear", "roles": (ROLE_ADMIN,)},
]


def visible_nav_items():
    """Menu items for the current user, with the current section marked active."""
    if not current_user.is_authenticated:
        return []
    items = []
    for item in NAV_ITEMS:
        if current_user.role in item["roles"] and item["endpoint"] in current_app.view_functions:
            section = item["endpoint"].split(".")[0]   # "members.edit" is still in "members"
            items.append({**item, "active": request.blueprint == section})
    return items
