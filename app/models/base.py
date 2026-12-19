"""Shared behaviour for all model classes."""
from dataclasses import fields


class RowModel:
    """Mixin that builds a model object from a database row.

    Every model is a dataclass whose field names match the table columns,
    so one generic from_row() works for all of them.
    """

    @classmethod
    def from_row(cls, row):
        if row is None:
            return None
        return cls(**{f.name: row[f.name] for f in fields(cls)})
