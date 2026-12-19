"""Payment model."""
from dataclasses import dataclass
from typing import Optional

from app.models.base import RowModel


@dataclass
class Payment(RowModel):
    id: int
    subscription_id: int
    amount: float
    payment_date: str
    method: str
    received_by: Optional[int]
