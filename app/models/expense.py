"""Expense and expense-payment models."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Expense:
    id: int
    title: str
    category_id: int
    category_name: str
    recurring_template_id: int | None
    amount: float
    expected_amount: float | None
    paid_amount: float
    expense_type: str  # 'fixed' | 'extra'
    status: str  # 'unpaid' | 'partially_paid' | 'paid'
    expense_date: str
    billing_month: str
    due_date: str | None
    paid_date: str | None
    payment_method: str
    description: str
    created_by: int
    created_by_name: str
    created_at: str
    updated_at: str

    @property
    def remaining(self) -> float:
        return round(max(0.0, float(self.amount) - float(self.paid_amount)), 2)

    @property
    def is_generated(self) -> bool:
        return self.recurring_template_id is not None


@dataclass(frozen=True)
class ExpensePayment:
    id: int
    expense_id: int
    amount: float
    payment_date: str
    payment_method: str
    notes: str
    created_by: int
    created_by_name: str
    created_at: str
