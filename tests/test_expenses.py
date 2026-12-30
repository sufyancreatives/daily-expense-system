"""Fixed / extra expenses, payments, recurring templates and categories."""
from __future__ import annotations

import pytest

from app.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from app.utils.date_helpers import Period
from conftest import (
    ACCOUNTANT_PASSWORD,
    VIEWER_PASSWORD,
    add_expense,
    add_income,
    expense_category_id,
    income_category_id,
    make_user,
    switch_login,
)

DEC = Period.for_month("2026-12")


# --------------------------------------------------------------- expenses
def test_fixed_expense_with_partial_initial_payment(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    expense_id = add_expense(
        ctx, actor, title="Electricity bill", amount=4500, category="Utilities",
        date="2026-12-05", due_date="2026-12-10", paid_amount=2000, paid_date="2026-12-06",
        payment_method="Cash",
    )
    expense = ctx.expenses.get_expense(actor, expense_id)
    assert expense.expense_type == "fixed"
    assert expense.amount == 4500.0
    assert expense.paid_amount == 2000.0
    assert expense.remaining == 2500.0
    assert expense.status == "partially_paid"
    assert expense.due_date == "2026-12-10"
    assert expense.billing_month == "2026-12"
    payments = ctx.expenses.list_payments(actor, expense_id)
    assert len(payments) == 1 and payments[0].amount == 2000.0 and payments[0].payment_date == "2026-12-06"


def test_payment_recording_status_progression_and_limits(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    expense_id = add_expense(ctx, actor, title="Home ration", amount=12000, date="2026-12-02")
    expense = ctx.expenses.get_expense(actor, expense_id)
    assert expense.status == "unpaid" and expense.paid_amount == 0.0

    ctx.expenses.record_payment(actor, expense_id, 5000, "2026-12-03", "Bank")
    expense = ctx.expenses.get_expense(actor, expense_id)
    assert expense.status == "partially_paid" and expense.paid_amount == 5000.0
    assert expense.paid_date == "2026-12-03"

    with pytest.raises(ValidationError):
        ctx.expenses.record_payment(actor, expense_id, 8000, "2026-12-04")  # exceeds remaining 7000
    with pytest.raises(ValidationError):
        ctx.expenses.record_payment(actor, expense_id, 0, "2026-12-04")
    with pytest.raises(ValidationError):
        ctx.expenses.record_payment(actor, expense_id, 100, "not-a-date")

    ctx.expenses.record_payment(actor, expense_id, 7000, "2026-12-20")
    expense = ctx.expenses.get_expense(actor, expense_id)
    assert expense.status == "paid" and expense.paid_amount == 12000.0 and expense.remaining == 0.0
    assert expense.paid_date == "2026-12-20"
    payments = ctx.expenses.list_payments(actor, expense_id)
    assert [p.amount for p in payments] == [7000.0, 5000.0]

    with pytest.raises(ValidationError):
        ctx.expenses.record_payment(actor, expense_id, 1, "2026-12-21")

    # Payment history is derived: deleting the latest payment reopens the bill
    latest = payments[0]
    ctx.expenses.delete_payment(actor, latest.id)
    expense = ctx.expenses.get_expense(actor, expense_id)
    assert expense.paid_amount == 5000.0
    assert expense.status == "partially_paid"
    assert expense.paid_date == "2026-12-03"

    actions = [log.action for log in ctx.repos["audit"].list(limit=50)]
    assert "expense.payment_recorded" in actions
    assert "expense.payment_deleted" in actions


def test_extra_expense_is_paid_on_record_and_updates_with_amount(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    expense_id = add_expense(
        ctx, actor, title="Vegetables", amount=1200, expense_type="extra", category="Vegetables",
        date="2026-12-11", payment_method="Cash",
    )
    expense = ctx.expenses.get_expense(actor, expense_id)
    assert expense.status == "paid"
    assert expense.paid_amount == 1200.0
    assert expense.paid_date == "2026-12-11"
    assert expense.due_date is None

    with pytest.raises(ValidationError):
        ctx.expenses.record_payment(actor, expense_id, 100, "2026-12-12")

    ctx.expenses.update_expense(
        actor,
        expense_id,
        {
            "title": "Vegetables and fruit",
            "category_id": expense_category_id(ctx, actor, "Vegetables", "extra"),
            "expense_type": "extra",
            "amount": 1500,
            "expense_date": "2026-12-12",
            "description": "Weekly market",
            "payment_method": "Cash",
        },
    )
    updated = ctx.expenses.get_expense(actor, expense_id)
    assert updated.amount == 1500.0 and updated.paid_amount == 1500.0
    assert updated.status == "paid" and updated.expense_date == "2026-12-12"


def test_editing_expense_rules(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    expense_id = add_expense(ctx, actor, title="Groceries", amount=3000, date="2026-12-04")
    ctx.expenses.record_payment(actor, expense_id, 1500, "2026-12-05")

    base = {
        "title": "Groceries",
        "category_id": expense_category_id(ctx, actor, "Groceries", "fixed"),
        "expense_type": "fixed",
        "amount": 3000,
        "expense_date": "2026-12-04",
        "description": "",
        "payment_method": "",
    }
    # Cannot reduce the bill below what was already paid
    with pytest.raises(ValidationError):
        ctx.expenses.update_expense(actor, expense_id, {**base, "amount": 1000})
    # Cannot switch expense type after creation
    with pytest.raises(ValidationError):
        ctx.expenses.update_expense(
            actor, expense_id,
            {**base, "expense_type": "extra", "category_id": expense_category_id(ctx, actor, "Vegetables", "extra")},
        )
    # Wrong category type is rejected
    with pytest.raises(ValidationError):
        ctx.expenses.update_expense(
            actor, expense_id,
            {**base, "category_id": expense_category_id(ctx, actor, "Vegetables", "extra")},
        )
    # Valid edits keep payment state
    ctx.expenses.update_expense(
        actor, expense_id,
        {**base, "title": "Monthly groceries", "amount": 3600, "due_date": "2026-12-08"},
    )
    updated = ctx.expenses.get_expense(actor, expense_id)
    assert updated.title == "Monthly groceries" and updated.amount == 3600.0
    assert updated.paid_amount == 1500.0 and updated.status == "partially_paid"
    assert updated.due_date == "2026-12-08"

    # Deleting the expense hides it and its payments
    ctx.expenses.delete_expense(actor, expense_id)
    with pytest.raises(NotFoundError):
        ctx.expenses.get_expense(actor, expense_id)
    assert ctx.expenses.list_payments(actor, expense_id) == []


def test_expense_validation(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    fixed_cat = expense_category_id(ctx, actor, "Utilities", "fixed")
    extra_cat = expense_category_id(ctx, actor, "Vegetables", "extra")
    base = {
        "title": "Bill", "category_id": fixed_cat, "expense_type": "fixed", "amount": 1000,
        "expense_date": "2026-12-05", "paid_amount": 0, "paid_date": None,
    }
    bad_payloads = [
        {**base, "amount": 0},
        {**base, "amount": -5},
        {**base, "title": ""},
        {**base, "expense_date": "05/12/2026"},
        {**base, "expense_type": "monthly"},
        {**base, "category_id": extra_cat},  # category type mismatch
        {**base, "category_id": 99999},
        {**base, "paid_amount": 1500},  # paid more than billed
        {**base, "paid_amount": -1},
        {**base, "due_date": "bad-date"},
    ]
    for payload in bad_payloads:
        with pytest.raises(ValidationError):
            ctx.expenses.create_expense(actor, payload)
    assert ctx.expenses.totals(actor, DEC)["total_count"] == 0


# -------------------------------------------------------------- templates
def make_template(ctx, actor, *, title, category="Home ration", amount=12000, due_day=5, notes=""):
    return ctx.expenses.create_template(
        actor,
        {
            "title": title,
            "category_id": expense_category_id(ctx, actor, category, "fixed"),
            "expected_amount": amount,
            "due_day": due_day,
            "notes": notes,
        },
    )


def test_recurring_generation_is_idempotent_and_keeps_months_separate(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    ration = make_template(ctx, actor, title="Home ration", amount=12000, due_day=5, notes="Monthly ration")
    bills = make_template(ctx, actor, title="Electricity bill", category="Utilities", amount=4500, due_day=31)
    inactive = make_template(ctx, actor, title="Old subscription", category="Other", amount=500, due_day=10)
    ctx.expenses.set_template_active(actor, inactive, False)

    # February 2026 has 28 days: due day 31 is clamped to the 28th
    created = ctx.expenses.generate_recurring_for_month(actor, "2026-02")
    assert created == 2
    assert ctx.expenses.generate_recurring_for_month(actor, "2026-02") == 0  # no duplicates

    feb = Period.for_month("2026-02")
    records = {r.title: r for r in ctx.expenses.list_expenses(actor, feb)}
    assert set(records) == {"Home ration", "Electricity bill"}
    assert records["Home ration"].due_date == "2026-02-05"
    assert records["Home ration"].expense_date == "2026-02-05"
    assert records["Electricity bill"].due_date == "2026-02-28"
    assert all(r.status == "unpaid" and r.paid_amount == 0 for r in records.values())
    assert records["Home ration"].recurring_template_id == ration
    assert records["Home ration"].expected_amount == 12000.0

    # March gets its own bills, February stays unchanged
    assert ctx.expenses.generate_recurring_for_month(actor, "2026-03") == 2
    march = {r.title: r for r in ctx.expenses.list_expenses(actor, Period.for_month("2026-03"))}
    assert march["Electricity bill"].due_date == "2026-03-31"
    assert len(ctx.expenses.list_expenses(actor, feb)) == 2

    # Generated bills are editable: actual bill differs from the estimate
    electric = records["Electricity bill"]
    ctx.expenses.update_expense(
        actor, electric.id,
        {
            "title": "Electricity bill", "category_id": electric.category_id, "expense_type": "fixed",
            "amount": 5200, "expense_date": electric.expense_date, "due_date": electric.due_date,
            "description": "Actual bill", "payment_method": "",
        },
    )
    ctx.expenses.record_payment(actor, electric.id, 5200, "2026-02-20")
    updated = ctx.expenses.get_expense(actor, electric.id)
    assert updated.amount == 5200.0 and updated.status == "paid"
    assert ctx.expenses.totals(actor, feb)["fixed_paid"] == 5200.0

    # A soft-deleted generated bill is not recreated for the same month
    ctx.expenses.delete_expense(actor, records["Home ration"].id)
    assert ctx.expenses.generate_recurring_for_month(actor, "2026-02") == 0

    # Inactive templates are skipped once reactivated? -> reactivating generates for a new month only
    ctx.expenses.set_template_active(actor, inactive, True)
    assert ctx.expenses.generate_recurring_for_month(actor, "2026-04") == 3
    assert ctx.expenses.totals(actor, feb)["fixed_billed"] == 5200.0


def test_template_management_rules(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    template_id = make_template(ctx, actor, title="Home ration")
    with pytest.raises(ValidationError):
        make_template(ctx, actor, title="Bad day", due_day=32)
    with pytest.raises(ValidationError):
        make_template(ctx, actor, title="Bad amount", amount=0)
    with pytest.raises(ValidationError):
        ctx.expenses.create_template(
            actor,
            {
                "title": "Wrong category", "expected_amount": 100,
                "category_id": expense_category_id(ctx, actor, "Vegetables", "extra"),
                "due_day": 5, "notes": "",
            },
        )
    ctx.expenses.update_template(
        actor, template_id,
        {
            "title": "Home ration (updated)",
            "category_id": expense_category_id(ctx, actor, "Groceries", "fixed"),
            "expected_amount": 13500, "due_day": 7, "notes": "Updated",
        },
    )
    template = [t for t in ctx.expenses.list_templates(actor) if t.id == template_id][0]
    assert template.title == "Home ration (updated)"
    assert template.expected_amount == 13500.0 and template.due_day == 7
    assert template.category_name == "Groceries"

    ctx.expenses.generate_recurring_for_month(actor, "2026-05")
    template = [t for t in ctx.expenses.list_templates(actor) if t.id == template_id][0]
    assert template.times_generated == 1
    with pytest.raises(ConflictError):
        ctx.expenses.delete_template(actor, template_id)  # in use -> deactivate instead

    unused_id = make_template(ctx, actor, title="Unused")
    ctx.expenses.delete_template(actor, unused_id)
    assert all(t.id != unused_id for t in ctx.expenses.list_templates(actor))


# --------------------------------------------------------------- categories
def test_category_management_and_safe_delete(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    category_id = ctx.categories.create_income_category(actor, "Freelance")
    with pytest.raises(ConflictError):
        ctx.categories.create_income_category(actor, "freelance")
    ctx.categories.update_income_category(actor, category_id, "Freelance work", True)
    assert any(c.name == "Freelance work" for c in ctx.categories.list_income_categories(actor))

    income_id = ctx.income.create_income(
        actor,
        {
            "title": "Design gig", "category_id": category_id, "amount": 8000,
            "income_type": "extra", "received_date": "2026-12-09", "description": "",
        },
    )
    with pytest.raises(ConflictError):
        ctx.categories.delete_income_category(actor, category_id)
    # Deactivation is allowed and the historical label is preserved
    ctx.categories.update_income_category(actor, category_id, "Freelance work", False)
    assert ctx.income.get_income(actor, income_id).category_name == "Freelance work"
    income_id_2 = add_income(ctx, actor, title="Test", amount=100, date="2026-12-10")

    unused_id = ctx.categories.create_income_category(actor, "Temporary")
    ctx.categories.delete_income_category(actor, unused_id)
    assert all(c.id != unused_id for c in ctx.categories.list_income_categories(actor))

    # Expense categories are scoped by type
    fixed = ctx.categories.create_expense_category(actor, "School fees", "fixed")
    extra = ctx.categories.create_expense_category(actor, "School fees", "extra")
    with pytest.raises(ConflictError):
        ctx.categories.create_expense_category(actor, "school fees", "fixed")
    fixed_expense_id = add_expense(
        ctx, actor, title="Term fee", amount=5000, category="School fees", date="2026-12-06"
    )
    with pytest.raises(ConflictError):
        ctx.categories.delete_expense_category(actor, fixed)  # used by an expense
    ctx.categories.delete_expense_category(actor, extra)  # same name, different type, unused
    assert ctx.expenses.get_expense(actor, fixed_expense_id).category_name == "School fees"

    # Permissions: accountant and viewer cannot manage categories (nor read them)
    make_user(ctx, actor, "acct", "Accountant", ACCOUNTANT_PASSWORD)
    make_user(ctx, actor, "viewer", "Viewer", VIEWER_PASSWORD)
    acct = switch_login(ctx, "acct", ACCOUNTANT_PASSWORD)
    with pytest.raises(PermissionDeniedError):
        ctx.categories.create_income_category(acct, "Hack")
    assert ctx.categories.list_income_categories(acct)  # readable for the income form
    viewer = switch_login(ctx, "viewer", VIEWER_PASSWORD)
    with pytest.raises(PermissionDeniedError):
        ctx.categories.list_income_categories(viewer)
    assert income_id_2


def test_expense_permissions(admin_ctx):
    ctx = admin_ctx
    admin = ctx.auth.current_user
    make_user(ctx, admin, "viewer", "Viewer", VIEWER_PASSWORD)
    viewer = switch_login(ctx, "viewer", VIEWER_PASSWORD)
    with pytest.raises(PermissionDeniedError):
        ctx.expenses.list_expenses(viewer, DEC)
    with pytest.raises(PermissionDeniedError):
        add_expense(ctx, viewer, title="Nope", amount=10)
    with pytest.raises(PermissionDeniedError):
        ctx.expenses.generate_recurring_for_month(viewer, "2026-12")
    with pytest.raises(PermissionDeniedError):
        ctx.expenses.list_templates(viewer)
    assert income_category_id  # keep helper import used
