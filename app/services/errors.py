"""Error type for business-rule problems (shown to the user as a message)."""


class ServiceError(Exception):
    """Raised when an action is not allowed, e.g. deleting a member who has payments."""
