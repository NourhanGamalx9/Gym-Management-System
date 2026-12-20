"""Subscription model."""
from dataclasses import dataclass
from typing import Optional

from app.models.base import RowModel
from app.utils.dates import subscription_status, to_date


@dataclass
class Subscription(RowModel):
    id: int
    member_id: int
    plan_id: int
    start_date: str
    end_date: str
    price_at_purchase: float
    created_by: Optional[int]

    def status(self, today=None):
        """upcoming / active / expiring_soon / expired (calculated, not stored)."""
        return subscription_status(self.start_date, self.end_date, today)

    def days_remaining(self, today=None):
        """Days left until the end date (negative if already expired)."""
        from datetime import date
        today = to_date(today) if today else date.today()
        return (to_date(self.end_date) - today).days
