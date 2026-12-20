"""Trainer model."""
from dataclasses import dataclass
from typing import Optional

from app.models.base import RowModel


@dataclass
class Trainer(RowModel):
    id: int
    first_name: str
    last_name: str
    phone: str
    email: Optional[str]
    specialization: str
    hire_date: str
    is_active: int

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"
