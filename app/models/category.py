"""Income and expense category models plus recurring bill templates."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class IncomeCategory:
    id: int
    name: str
    is_active: bool
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ExpenseCategory:
    id: int
    name: str
    expense_type: str  # 'fixed' | 'extra'
    is_active: bool
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class RecurringTemplate:
    id: int
    category_id: int
    category_name: str
    title: str
    expected_amount: float
    due_day: int
    notes: str
    is_active: bool
    created_at: str
    updated_at: str
    times_generated: int = 0
