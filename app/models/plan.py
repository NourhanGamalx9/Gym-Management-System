"""Membership plan model."""
from dataclasses import dataclass

from app.models.base import RowModel


@dataclass
class MembershipPlan(RowModel):
    id: int
    name: str
    duration_days: int
    price: float
    is_active: int
