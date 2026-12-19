"""Fixed values shared by the whole application (single source of truth)."""

# --- Roles -----------------------------------------------------------------
ROLE_ADMIN = "admin"
ROLE_STAFF = "staff"
ROLES = (ROLE_ADMIN, ROLE_STAFF)

# --- Allowed values for fixed-choice fields --------------------------------
PAYMENT_METHODS = ("cash", "card", "bank_transfer", "mobile_wallet")
GENDERS = ("male", "female")

# --- Subscription status names ---------------------------------------------
STATUS_UPCOMING = "upcoming"          # starts in the future (e.g. an early renewal)
STATUS_ACTIVE = "active"
STATUS_EXPIRING_SOON = "expiring_soon"  # still active, but ends within EXPIRING_SOON_DAYS
STATUS_EXPIRED = "expired"

# A subscription with this many days (or fewer) left is "expiring soon".
EXPIRING_SOON_DAYS = 7

# Currency shown in the interface.
CURRENCY = "EGP"

# Dates are stored in SQLite as ISO text: YYYY-MM-DD.
DATE_FORMAT = "%Y-%m-%d"

# --- Member status names (a member's status comes from their subscriptions) ---
MEMBER_ACTIVE = "active"      # has a subscription that covers today
MEMBER_EXPIRED = "expired"    # had subscriptions, but none covers today
MEMBER_INACTIVE = "inactive"  # never subscribed (or only a future-dated subscription)
