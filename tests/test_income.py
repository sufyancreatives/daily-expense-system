"""Monthly income service tests."""
from __future__ import annotations

import pytest

from app.errors import NotFoundError, PermissionDeniedError, ValidationError
from app.utils.date_helpers import Period
from conftest import (
    ACCOUNTANT_PASSWORD,
    VIEWER_PASSWORD,
    income_category_id,
    make_user,
    switch_login,
)

DEC = Period.for_month("2026-12")


def create_income(ctx, actor, category="Salary", **overrides):
    payload = {
        "title": "December salary",
        "category_id": income_category_id(ctx, actor, category),
        "amount": "40000",
        "income_type": "regular",
        "received_date": "2026-12-01",
        "description": "Main income",
    }
    payload.update(overrides)
    return ctx.income.create_income(actor, payload)


def test_create_list_search_and_totals(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    salary = income_category_id(ctx, actor, "Salary")
    business = income_category_id(ctx, actor, "Business")
    i1 = ctx.income.create_income(
        actor,
        {
            "title": "December salary",
            "category_id": salary,
            "amount": "40000",
            "income_type": "regular",
            "received_date": "2026-12-01",
            "description": "Main income",
        },
    )
    i2 = ctx.income.create_income(
        actor,
        {
            "title": "Side project",
            "category_id": business,
            "amount": 5000.5,
            "income_type": "extra",
            "received_date": "2026-12-15",
            "description": "Website work",
        },
    )
    create_income(ctx, actor, title="November salary", received_date="2026-11-30")

    records = ctx.income.list_income(actor, DEC)
    assert [r.id for r in records] == [i2, i1]  # newest date first
    assert records[0].category_name == "Business"

    totals = ctx.income.totals(actor, DEC)
    assert totals == {"regular": 40000.0, "extra": 5000.5, "total": 45000.5, "count": 2}

    assert [r.id for r in ctx.income.list_income(actor, DEC, search="side")] == [i2]
    assert [r.id for r in ctx.income.list_income(actor, DEC, search="Salary")] == [i1]
    assert ctx.income.list_income(actor, Period.for_month("2027-01")) == []


def test_income_update_and_soft_delete_are_audited(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    income_id = create_income(ctx, actor, amount="1000", title="Old title")
    before = ctx.income.get_income(actor, income_id)

    ctx.income.update_income(
        actor,
        income_id,
        {
            "title": "Corrected title",
            "category_id": income_category_id(ctx, actor, "Business"),
            "amount": "2500",
            "income_type": "extra",
            "received_date": "2026-12-05",
            "description": "Updated note",
        },
    )
    updated = ctx.income.get_income(actor, income_id)
    assert updated.title == "Corrected title"
    assert updated.amount == 2500.0
    assert updated.category_name == "Business"
    assert updated.income_type == "extra"
    assert updated.received_date == "2026-12-05"

    ctx.income.delete_income(actor, income_id)
    with pytest.raises(NotFoundError):
        ctx.income.get_income(actor, income_id)
    assert ctx.income.list_income(actor, DEC) == []
    assert ctx.income.totals(actor, DEC)["total"] == 0
    # Soft delete: the row still exists with deleted_at set
    row = ctx.db.conn.execute("SELECT deleted_at, deleted_by FROM income WHERE id = ?", (income_id,)).fetchone()
    assert row["deleted_at"] is not None and row["deleted_by"] == actor.id
    with pytest.raises(NotFoundError):
        ctx.income.delete_income(actor, income_id)

    logs = {log.action: log for log in ctx.repos["audit"].list(limit=50)}
    assert "income.created" in logs and "income.updated" in logs and "income.deleted" in logs
    assert before.amount == 1000.0
    assert '"amount": 1000.0' in logs["income.updated"].old_values
    assert '"amount": 2500.0' in logs["income.updated"].new_values


@pytest.mark.parametrize(
    "overrides",
    [
        {"amount": 0},
        {"amount": -50},
        {"amount": "abc"},
        {"amount": "NaN"},
        {"amount": "Infinity"},
        {"amount": "999999999999999999"},
        {"amount": 100.456},  # more than two decimal places
        {"title": "   "},
        {"received_date": "2026-13-01"},
        {"received_date": ""},
        {"income_type": "bonus"},
        {"category_id": 99999},
    ],
)
def test_income_validation_rejects_bad_input(admin_ctx, overrides):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    with pytest.raises(ValidationError):
        create_income(ctx, actor, **overrides)
    assert ctx.income.totals(actor, DEC)["count"] == 0


def test_inactive_category_is_blocked_for_new_records(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    salary = income_category_id(ctx, actor, "Salary")
    existing_id = create_income(ctx, actor)
    ctx.categories.update_income_category(actor, salary, "Salary", False)

    with pytest.raises(ValidationError):
        create_income(ctx, actor, title="Blocked")
    with pytest.raises(ValidationError):
        create_income(ctx, actor, category="Business", category_id=salary, title="Blocked")

    # Editing an old record keeps its (now inactive) category, renaming the title is fine
    record = ctx.income.get_income(actor, existing_id)
    ctx.income.update_income(
        actor,
        existing_id,
        {
            "title": "Renamed salary",
            "category_id": salary,
            "amount": record.amount,
            "income_type": record.income_type,
            "received_date": record.received_date,
            "description": "",
        },
    )
    assert ctx.income.get_income(actor, existing_id).title == "Renamed salary"


def test_income_permissions_for_accountant_and_viewer(admin_ctx):
    ctx = admin_ctx
    admin = ctx.auth.current_user
    make_user(ctx, admin, "acct", "Accountant", ACCOUNTANT_PASSWORD)
    make_user(ctx, admin, "viewer", "Viewer", VIEWER_PASSWORD)

    acct = switch_login(ctx, "acct", ACCOUNTANT_PASSWORD)
    income_id = create_income(ctx, acct, amount=1200, received_date="2026-12-03")
    ctx.income.update_income(
        acct,
        income_id,
        {
            "title": "Edited by accountant",
            "category_id": income_category_id(ctx, acct, "Salary"),
            "amount": 1500,
            "income_type": "regular",
            "received_date": "2026-12-03",
            "description": "",
        },
    )
    ctx.income.delete_income(acct, income_id)

    viewer = switch_login(ctx, "viewer", VIEWER_PASSWORD)
    with pytest.raises(PermissionDeniedError):
        create_income(ctx, viewer)
    with pytest.raises(PermissionDeniedError):
        ctx.income.list_income(viewer, DEC)
    with pytest.raises(PermissionDeniedError):
        ctx.income.totals(viewer, DEC)
