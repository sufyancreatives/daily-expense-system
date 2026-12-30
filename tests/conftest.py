"""Shared pytest fixtures. Tests run against a throwaway project folder."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import build_paths  # noqa: E402
from app.context import build_context  # noqa: E402

ADMIN_PASSWORD = "Strong#Pass2026"
ACCOUNTANT_PASSWORD = "Books#Pass2026"
VIEWER_PASSWORD = "Look#Pass2026"


@pytest.fixture
def paths(tmp_path):
    return build_paths(tmp_path)


@pytest.fixture
def ctx(paths):
    context = build_context(paths)
    yield context
    context.db.close()


@pytest.fixture
def admin_ctx(ctx):
    """Context with an initial admin created and signed in."""
    ctx.auth.create_initial_admin("admin", ADMIN_PASSWORD, ADMIN_PASSWORD)
    ctx.auth.login("admin", ADMIN_PASSWORD)
    return ctx


def make_user(ctx, admin, username: str, role: str, password: str) -> int:
    return ctx.users.create_user(admin, username, role, password, password)


def switch_login(ctx, username: str, password: str):
    if ctx.auth.is_authenticated:
        ctx.auth.logout()
    return ctx.auth.login(username, password)


def income_category_id(ctx, actor, name: str = "Salary") -> int:
    for category in ctx.categories.list_income_categories(actor):
        if category.name == name:
            return category.id
    raise AssertionError(f"Income category {name!r} not found")


def expense_category_id(ctx, actor, name: str, expense_type: str) -> int:
    for category in ctx.categories.list_expense_categories(actor, expense_type=expense_type):
        if category.name == name:
            return category.id
    raise AssertionError(f"Expense category {name!r} ({expense_type}) not found")


def add_income(ctx, actor, *, title="Salary", amount=40000, income_type="regular", date="2026-12-01",
               category="Salary", description=""):
    return ctx.income.create_income(
        actor,
        {
            "title": title,
            "category_id": income_category_id(ctx, actor, category),
            "amount": amount,
            "income_type": income_type,
            "received_date": date,
            "description": description,
        },
    )


def add_expense(ctx, actor, *, title, amount, expense_type="fixed", date="2026-12-05", category=None,
                paid_amount=0, paid_date=None, due_date=None, description="", payment_method=""):
    if category is None:
        category = "Home ration" if expense_type == "fixed" else "Vegetables"
    return ctx.expenses.create_expense(
        actor,
        {
            "title": title,
            "category_id": expense_category_id(ctx, actor, category, expense_type),
            "amount": amount,
            "expected_amount": None,
            "expense_type": expense_type,
            "expense_date": date,
            "due_date": due_date,
            "paid_amount": paid_amount,
            "paid_date": paid_date,
            "description": description,
            "payment_method": payment_method,
        },
    )


def add_loan(ctx, actor, *, person, amount, loan_type="borrowed", date="2026-12-05", description=""):
    return ctx.loans.create_loan(
        actor,
        {
            "person_name": person,
            "contact_number": "",
            "loan_type": loan_type,
            "original_amount": amount,
            "loan_date": date,
            "description": description,
        },
    )
