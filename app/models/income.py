"""Income record model."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class IncomeRecord:
    id: int
    title: str
    category_id: int
    category_name: str
    amount: float
    income_type: str  # 'regular' | 'extra'
    received_date: str
    description: str
    created_by: int
    created_by_name: str
    created_at: str
    updated_at: str
