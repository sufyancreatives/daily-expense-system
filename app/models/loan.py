"""Udhar (borrowed / lent money) models."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Loan:
    id: int
    person_name: str
    contact_number: str | None
    loan_type: str  # 'borrowed' | 'lent'
    original_amount: float
    loan_date: str
    description: str
    status: str  # 'pending' | 'partially_paid' | 'paid'
    created_by: int
    created_by_name: str
    created_at: str
    updated_at: str
    repaid_amount: float = 0.0
    outstanding: float = 0.0


@dataclass(frozen=True)
class LoanTransaction:
    id: int
    loan_id: int
    transaction_type: str  # 'repayment_made' | 'repayment_received'
    amount: float
    transaction_date: str
    notes: str
    created_by: int
    created_by_name: str
    created_at: str
