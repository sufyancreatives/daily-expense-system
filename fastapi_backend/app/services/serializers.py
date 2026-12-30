"""Dict serializers. Money is always emitted as a 2-decimal string."""

from __future__ import annotations

from decimal import Decimal
from typing import Iterable

from app.models import (
    Expense,
    ExpenseCategory,
    ExpensePayment,
    Income,
    IncomeCategory,
    Loan,
    LoanTransaction,
    PlatformAdmin,
    RecurringExpenseTemplate,
    User,
)
from app.services.common import D, ZERO, iso, money


def serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "email_verified": bool(user.email_verified),
        "is_active": bool(user.is_active),
        "account_status": user.account_status,
        "pending_email": user.pending_email,
        "last_login_at": iso(user.last_login_at),
        "created_at": iso(user.created_at),
        "updated_at": iso(user.updated_at),
        "permissions": ["user"],
    }


def serialize_admin(admin: PlatformAdmin) -> dict:
    return {
        "id": admin.id,
        "full_name": admin.full_name,
        "email": admin.email,
        "is_active": bool(admin.is_active),
        "last_login_at": iso(admin.last_login_at),
        "created_at": iso(admin.created_at),
        "role": "super_admin",
    }


def serialize_income_category(row: IncomeCategory) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "kind": "income",
        "is_active": bool(row.is_active),
    }


def serialize_expense_category(row: ExpenseCategory) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "kind": "expense",
        "expense_type": row.expense_type,
        "is_active": bool(row.is_active),
    }


def serialize_income(row: Income, category_name: str | None = None) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "amount": money(row.amount),
        "income_type": row.income_type,
        "received_date": iso(row.received_date),
        "category_id": row.category_id,
        "category_name": category_name,
        "description": row.description,
        "created_at": iso(row.created_at),
        "updated_at": iso(row.updated_at),
    }


def serialize_template(row: RecurringExpenseTemplate, category_name: str | None = None) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "category_id": row.category_id,
        "category_name": category_name,
        "expected_amount": money(row.expected_amount),
        "due_day": row.due_day,
        "is_active": bool(row.is_active),
        "created_at": iso(row.created_at),
        "updated_at": iso(row.updated_at),
    }


def serialize_payment(row: ExpensePayment) -> dict:
    return {
        "id": row.id,
        "expense_id": row.expense_id,
        "amount": money(row.amount),
        "payment_date": iso(row.payment_date),
        "notes": row.notes,
        "created_at": iso(row.created_at),
    }


def serialize_bill(
    bill: Expense,
    category_name: str | None = None,
    payments: Iterable[ExpensePayment] | None = None,
) -> dict:
    pay_list = sorted(list(payments or []), key=lambda p: (p.payment_date, p.id))
    paid = sum((D(p.amount) for p in pay_list), ZERO)
    remaining = max(D(bill.amount) - paid, ZERO)
    if paid <= ZERO:
        status = "unpaid"
    elif remaining > ZERO:
        status = "partially_paid"
    else:
        status = "paid"
    return {
        "id": bill.id,
        "template_id": bill.recurring_template_id,
        "title": bill.title,
        "category_id": bill.category_id,
        "category_name": category_name,
        "expense_type": "fixed",
        "amount": money(bill.amount),
        "expected_amount": money(bill.expected_amount) if bill.expected_amount is not None else None,
        "paid_amount": money(paid),
        "remaining_amount": money(remaining),
        "billing_month": bill.billing_month,
        "expense_date": iso(bill.expense_date),
        "due_date": iso(bill.due_date),
        "status": status,
        "notes": bill.notes,
        "payments": [serialize_payment(p) for p in pay_list],
        "created_at": iso(bill.created_at),
        "updated_at": iso(bill.updated_at),
    }


def serialize_daily(expense: Expense, category_name: str | None = None) -> dict:
    return {
        "id": expense.id,
        "title": expense.title,
        "amount": money(expense.amount),
        "expense_date": iso(expense.expense_date),
        "category_id": expense.category_id,
        "category_name": category_name,
        "notes": expense.notes,
        "created_at": iso(expense.created_at),
        "updated_at": iso(expense.updated_at),
    }


def serialize_loan_transaction(tx: LoanTransaction) -> dict:
    return {
        "id": tx.id,
        "loan_id": tx.loan_id,
        "transaction_type": tx.transaction_type,
        "amount": money(tx.amount),
        "transaction_date": iso(tx.transaction_date),
        "notes": tx.notes,
        "created_at": iso(tx.created_at),
    }


def loan_settled_amount(loan: Loan, transactions: Iterable[LoanTransaction]) -> Decimal:
    return sum((D(t.amount) for t in transactions), ZERO)


def loan_status(original: Decimal, settled: Decimal) -> str:
    if settled <= ZERO:
        return "outstanding"
    if settled < D(original):
        return "partial"
    return "settled"


def serialize_loan(loan: Loan, transactions: Iterable[LoanTransaction] | None = None) -> dict:
    tx_list = sorted(
        [t for t in (transactions or []) if t.deleted_at is None and t.loan_id == loan.id],
        key=lambda t: (t.transaction_date, t.id),
        reverse=True,
    )
    settled = loan_settled_amount(loan, tx_list)
    outstanding = max(D(loan.original_amount) - settled, ZERO)
    return {
        "id": loan.id,
        "loan_type": loan.loan_type,
        "person_name": loan.person_name,
        "contact_number": loan.contact_number,
        "original_amount": money(loan.original_amount),
        "loan_date": iso(loan.loan_date),
        "expected_return_date": iso(loan.expected_return_date),
        "description": loan.description,
        "status": loan_status(loan.original_amount, settled),
        "settled_amount": money(settled),
        "outstanding_amount": money(outstanding),
        "transactions": [serialize_loan_transaction(t) for t in tx_list],
        "created_at": iso(loan.created_at),
        "updated_at": iso(loan.updated_at),
    }
