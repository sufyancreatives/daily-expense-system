"""Udhar (borrowed / lent money) service tests."""
from __future__ import annotations

import pytest

from app.errors import NotFoundError, PermissionDeniedError, ValidationError
from conftest import (
    ACCOUNTANT_PASSWORD,
    VIEWER_PASSWORD,
    add_loan,
    make_user,
    switch_login,
)


def test_borrowed_loan_repayment_flow(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    loan_id = add_loan(ctx, actor, person="Sufyan", amount=10000, loan_type="borrowed", date="2026-12-01")

    loan = ctx.loans.get_loan(actor, loan_id)
    assert loan.outstanding == 10000.0 and loan.repaid_amount == 0.0 and loan.status == "pending"

    tx_id = ctx.loans.add_transaction(actor, loan_id, 5000, "2026-12-10", "First installment")
    loan = ctx.loans.get_loan(actor, loan_id)
    assert loan.repaid_amount == 5000.0
    assert loan.outstanding == 5000.0
    assert loan.status == "partially_paid"

    [tx] = ctx.loans.list_transactions(actor, loan_id)
    assert tx.id == tx_id and tx.transaction_type == "repayment_made" and tx.amount == 5000.0
    assert tx.notes == "First installment"

    # Overpayment is rejected
    with pytest.raises(ValidationError):
        ctx.loans.add_transaction(actor, loan_id, 5000.01, "2026-12-11")
    with pytest.raises(ValidationError):
        ctx.loans.add_transaction(actor, loan_id, -100, "2026-12-11")
    with pytest.raises(ValidationError):
        ctx.loans.add_transaction(actor, loan_id, 5000, "10-12-2026")

    ctx.loans.add_transaction(actor, loan_id, 5000, "2026-12-20")
    loan = ctx.loans.get_loan(actor, loan_id)
    assert loan.outstanding == 0.0 and loan.status == "paid" and loan.repaid_amount == 10000.0
    with pytest.raises(ValidationError):
        ctx.loans.add_transaction(actor, loan_id, 1, "2026-12-21")

    actions = [log.action for log in ctx.repos["audit"].list(limit=60)]
    assert "loan.created" in actions
    assert actions.count("loan.repayment_recorded") == 2


def test_lent_loan_receives_repayments(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    loan_id = add_loan(ctx, actor, person="Bilal", amount=7000, loan_type="lent", date="2026-12-02")
    ctx.loans.add_transaction(actor, loan_id, 3000, "2026-12-12")

    loan = ctx.loans.get_loan(actor, loan_id)
    assert loan.loan_type == "lent"
    assert loan.repaid_amount == 3000.0
    assert loan.outstanding == 4000.0
    assert loan.status == "partially_paid"

    [tx] = ctx.loans.list_transactions(actor, loan_id)
    assert tx.transaction_type == "repayment_received"

    with pytest.raises(ValidationError):
        ctx.loans.add_transaction(actor, loan_id, 4001, "2026-12-13")

    totals = ctx.loans.totals(actor)
    assert totals["lent_outstanding"] == 4000.0
    assert totals["borrowed_outstanding"] == 0.0
    assert totals["net_position"] == 4000.0


def test_update_loan_constraints_and_status_recompute(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    loan_id = add_loan(ctx, actor, person="Sufyan", amount=10000, loan_type="borrowed")
    ctx.loans.add_transaction(actor, loan_id, 4000, "2026-12-05")

    with pytest.raises(ValidationError):
        ctx.loans.update_loan(
            actor, loan_id,
            {"person_name": "Sufyan", "contact_number": "", "loan_type": "borrowed",
             "original_amount": 3000, "loan_date": "2026-12-01", "description": ""},
        )
    with pytest.raises(ValidationError):
        ctx.loans.update_loan(
            actor, loan_id,
            {"person_name": "Sufyan", "contact_number": "", "loan_type": "lent",
             "original_amount": 10000, "loan_date": "2026-12-01", "description": ""},
        )
    with pytest.raises(ValidationError):
        ctx.loans.update_loan(
            actor, loan_id,
            {"person_name": "  ", "contact_number": "", "loan_type": "borrowed",
             "original_amount": 10000, "loan_date": "2026-12-01", "description": ""},
        )

    ctx.loans.update_loan(
        actor, loan_id,
        {"person_name": "Sufyan Ali", "contact_number": "0300-1234567", "loan_type": "borrowed",
         "original_amount": 4000, "loan_date": "2026-12-01", "description": "Settled by correction"},
    )
    loan = ctx.loans.get_loan(actor, loan_id)
    assert loan.person_name == "Sufyan Ali" and loan.contact_number == "0300-1234567"
    assert loan.original_amount == 4000.0 and loan.outstanding == 0.0 and loan.status == "paid"

    ctx.loans.update_loan(
        actor, loan_id,
        {"person_name": "Sufyan Ali", "contact_number": "", "loan_type": "borrowed",
         "original_amount": 9000, "loan_date": "2026-12-01", "description": ""},
    )
    loan = ctx.loans.get_loan(actor, loan_id)
    assert loan.outstanding == 5000.0 and loan.status == "partially_paid"


def test_edit_and_delete_repayment_transactions(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    loan_id = add_loan(ctx, actor, person="Sufyan", amount=10000, loan_type="borrowed")
    tx_id = ctx.loans.add_transaction(actor, loan_id, 4000, "2026-12-05", "Initial")

    with pytest.raises(ValidationError):
        ctx.loans.update_transaction(actor, tx_id, 10001, "2026-12-05", "Too much")
    with pytest.raises(ValidationError):
        ctx.loans.update_transaction(actor, tx_id, 0, "2026-12-05", "Zero")
    ctx.loans.update_transaction(actor, tx_id, 10000, "2026-12-06", "Full and final")
    loan = ctx.loans.get_loan(actor, loan_id)
    assert loan.status == "paid" and loan.outstanding == 0.0 and loan.repaid_amount == 10000.0
    tx = [t for t in ctx.loans.list_transactions(actor, loan_id) if t.id == tx_id][0]
    assert tx.amount == 10000.0 and tx.transaction_date == "2026-12-06" and tx.notes == "Full and final"

    ctx.loans.delete_transaction(actor, tx_id)
    loan = ctx.loans.get_loan(actor, loan_id)
    assert loan.repaid_amount == 0.0 and loan.outstanding == 10000.0 and loan.status == "pending"
    with pytest.raises(NotFoundError):
        ctx.loans.update_transaction(actor, tx_id, 100, "2026-12-07", "")

    actions = [log.action for log in ctx.repos["audit"].list(limit=40)]
    assert "loan.repayment_updated" in actions and "loan.repayment_deleted" in actions


def test_delete_loan_hides_repayments_and_totals(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    loan_id = add_loan(ctx, actor, person="Sufyan", amount=10000, loan_type="borrowed")
    ctx.loans.add_transaction(actor, loan_id, 2000, "2026-12-05")
    assert ctx.loans.totals(actor)["borrowed_outstanding"] == 8000.0

    ctx.loans.delete_loan(actor, loan_id)
    assert ctx.loans.list_loans(actor) == []
    assert ctx.loans.totals(actor)["borrowed_outstanding"] == 0.0
    with pytest.raises(NotFoundError):
        ctx.loans.get_loan(actor, loan_id)
    rows = ctx.db.conn.execute(
        "SELECT deleted_at FROM loan_transactions WHERE loan_id = ?", (loan_id,)
    ).fetchall()
    assert rows and all(row["deleted_at"] for row in rows)


def test_loan_listing_filters_and_permissions(admin_ctx):
    ctx = admin_ctx
    admin = ctx.auth.current_user
    b1 = add_loan(ctx, admin, person="Sufyan", amount=10000, loan_type="borrowed", date="2026-12-01")
    l1 = add_loan(ctx, admin, person="Bilal", amount=7000, loan_type="lent", date="2026-12-02")
    add_loan(ctx, admin, person="Kamran", amount=500, loan_type="borrowed", date="2026-12-03")

    borrowed = ctx.loans.list_loans(admin, loan_type="borrowed")
    assert len(borrowed) == 2 and all(loan.loan_type == "borrowed" for loan in borrowed)
    assert b1 in {loan.id for loan in borrowed}
    assert [loan.id for loan in ctx.loans.list_loans(admin, loan_type="lent")] == [l1]
    assert [loan.id for loan in ctx.loans.list_loans(admin, search="suf")] == [b1]
    assert [loan.id for loan in ctx.loans.list_loans(admin, settled=False)] and all(
        loan.status != "paid" for loan in ctx.loans.list_loans(admin, settled=False)
    )

    make_user(ctx, admin, "acct", "Accountant", ACCOUNTANT_PASSWORD)
    make_user(ctx, admin, "viewer", "Viewer", VIEWER_PASSWORD)
    acct = switch_login(ctx, "acct", ACCOUNTANT_PASSWORD)
    acct_loan = add_loan(ctx, acct, person="Accountant's friend", amount=100, loan_type="lent")
    ctx.loans.add_transaction(acct, acct_loan, 50, "2026-12-04")
    assert ctx.loans.totals(acct)["lent_outstanding"] == 7050.0

    viewer = switch_login(ctx, "viewer", VIEWER_PASSWORD)
    with pytest.raises(PermissionDeniedError):
        ctx.loans.list_loans(viewer)
    with pytest.raises(PermissionDeniedError):
        add_loan(ctx, viewer, person="Nope", amount=10)
    with pytest.raises(PermissionDeniedError):
        ctx.loans.add_transaction(viewer, b1, 10, "2026-12-06")
