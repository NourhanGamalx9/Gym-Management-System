"""Member model."""
from dataclasses import dataclass
from typing import Optional

from app.models.base import RowModel


@dataclass
class Member(RowModel):
    id: int
    member_code: str
    first_name: str
    last_name: str
    phone: str
    email: Optional[str]
    gender: str
    date_of_birth: Optional[str]
    join_date: str
    trainer_id: Optional[int]
    notes: Optional[str]

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"
