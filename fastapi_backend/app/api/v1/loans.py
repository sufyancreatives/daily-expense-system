"""Udhar (borrowed money) and lent money with partial repayments / receipts.

Original borrowed principal counts in total expenses for its loan month; original
lent principal counts in total income for its loan month. Repayments and returns
never change the original principal or get counted again as new income/expenses;
they only reduce the outstanding balance. Transactions are validated against the
outstanding balance and are always scoped by user_id.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import AuthContext, client_ip, get_auth, now_utc
from app.models import Loan, LoanTransaction
from app.schemas import LoanPayload, LoanTransactionPayload, LoanUpdatePayload
from app.services.audit import log_audit
from app.services.calc import core_month_raw
from app.services.common import (
    D,
    ZERO,
    current_month,
    iso,
    money,
    month_bounds,
    month_label,
)
from app.services.serializers import loan_settled_amount, loan_status, serialize_loan
from app.services.settings_store import get_user_settings

router = APIRouter(prefix="/loans", tags=["loans"])


def _own_loan(db: Session, uid: int, loan_id: int) -> Loan:
    row = (
        db.query(Loan)
        .filter(Loan.id == loan_id, Loan.user_id == uid, Loan.deleted_at.is_(None))
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Loan record not found.")
    return row


def _loan_transactions(db: Session, uid: int, loan_ids: list[int]) -> dict[int, list[LoanTransaction]]:
    result: dict[int, list[LoanTransaction]] = {}
    if not loan_ids:
        return result
    rows = (
        db.query(LoanTransaction)
        .filter(
            LoanTransaction.user_id == uid,
            LoanTransaction.loan_id.in_(loan_ids),
            LoanTransaction.deleted_at.is_(None),
        )
        .order_by(LoanTransaction.transaction_date.asc(), LoanTransaction.id.asc())
        .all()
    )
    for tx in rows:
        result.setdefault(tx.loan_id, []).append(tx)
    return result


def _snapshot(loan: Loan, settled: Decimal) -> dict:
    return {
        "loan_type": loan.loan_type,
        "person_name": loan.person_name,
        "contact_number": loan.contact_number,
        "original_amount": money(loan.original_amount),
        "loan_date": iso(loan.loan_date),
        "expected_return_date": iso(loan.expected_return_date),
        "description": loan.description,
        "status": loan_status(loan.original_amount, settled),
        "settled_amount": money(settled),
        "outstanding_amount": money(max(D(loan.original_amount) - settled, ZERO)),
    }


def _overall_totals(db: Session, uid: int) -> dict:
    loans = db.query(Loan).filter(Loan.user_id == uid, Loan.deleted_at.is_(None)).all()
    txns = (
        db.query(LoanTransaction)
        .filter(LoanTransaction.user_id == uid, LoanTransaction.deleted_at.is_(None))
        .all()
    )
    settled_by_loan: dict[int, Decimal] = {}
    for tx in txns:
        settled_by_loan[tx.loan_id] = settled_by_loan.get(tx.loan_id, ZERO) + D(tx.amount)

    borrowed_original = lent_original = borrowed_settled = lent_settled = ZERO
    repayments_total = receipts_total = ZERO
    for loan in loans:
        settled = settled_by_loan.get(loan.id, ZERO)
        if loan.loan_type == "borrowed":
            borrowed_original += D(loan.original_amount)
            borrowed_settled += settled
            repayments_total += settled
        else:
            lent_original += D(loan.original_amount)
            lent_settled += settled
            receipts_total += settled
    return {
        "borrowed_original": money(borrowed_original),
        "borrowed_repaid": money(borrowed_settled),
        "borrowed_outstanding": money(max(borrowed_original - borrowed_settled, ZERO)),
        "lent_original": money(lent_original),
        "lent_received": money(lent_settled),
        "lent_outstanding": money(max(lent_original - lent_settled, ZERO)),
        "repayments_made_total": money(repayments_total),
        "receipts_received_total": money(receipts_total),
    }


@router.get("")
def list_loans(
    loan_type: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = None,
    month: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    us = get_user_settings(db, uid)
    if loan_type is not None and loan_type not in ("borrowed", "lent"):
        raise HTTPException(status_code=400, detail="Invalid loan type filter.")
    if status_filter is not None and status_filter not in ("outstanding", "partial", "settled"):
        raise HTTPException(status_code=400, detail="Invalid loan status filter.")

    q = db.query(Loan).filter(Loan.user_id == uid, Loan.deleted_at.is_(None))
    if loan_type:
        q = q.filter(Loan.loan_type == loan_type)
    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter(or_(Loan.person_name.like(term), Loan.contact_number.like(term)))
    loans = q.order_by(Loan.loan_date.desc(), Loan.id.desc()).all()
    tx_map = _loan_transactions(db, uid, [l.id for l in loans])
    items = [serialize_loan(l, tx_map.get(l.id, [])) for l in loans]
    if status_filter:
        items = [i for i in items if i["status"] == status_filter]

    total = len(items)
    start = (page - 1) * page_size
    month = month or current_month(us.get("timezone"))
    month_bounds(month)
    core = core_month_raw(db, uid, month)

    return {
        "items": items[start : start + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
        "totals": _overall_totals(db, uid),
        "month": month,
        "month_label": month_label(month),
        "month_totals": {
            "borrowed_money": money(core["borrowed_money"]),
            "lent_money": money(core["lent_money"]),
            "borrowed_repayments_made": money(core["borrowing_repayments_made"]),
            "lending_receipts_received": money(core["lending_receipts_received"]),
        },
    }


@router.post("", status_code=201)
def create_loan(
    payload: LoanPayload,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    loan = Loan(
        user_id=uid,
        person_name=payload.person_name,
        contact_number=payload.contact_number,
        loan_type=payload.loan_type,
        original_amount=D(payload.original_amount),
        loan_date=payload.loan_date,
        expected_return_date=payload.expected_return_date,
        status="outstanding",
        description=payload.description,
    )
    db.add(loan)
    db.flush()
    log_audit(
        db, uid, "loan.created", "loan", loan.id,
        new=_snapshot(loan, ZERO), ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(loan)
    return serialize_loan(loan, [])


@router.put("/{loan_id}")
def update_loan(
    loan_id: int,
    payload: LoanUpdatePayload,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    loan = _own_loan(db, uid, loan_id)
    txns = _loan_transactions(db, uid, [loan.id]).get(loan.id, [])
    settled = loan_settled_amount(loan, txns)
    if D(payload.original_amount) < settled:
        raise HTTPException(
            status_code=400,
            detail=f"Original amount cannot be less than the amount already settled (Rs. {money(settled)}).",
        )
    old = _snapshot(loan, settled)
    loan.person_name = payload.person_name
    loan.contact_number = payload.contact_number
    loan.original_amount = D(payload.original_amount)
    loan.loan_date = payload.loan_date
    loan.expected_return_date = payload.expected_return_date
    loan.description = payload.description
    loan.status = loan_status(loan.original_amount, settled)
    loan.updated_at = now_utc()
    log_audit(
        db, uid, "loan.updated", "loan", loan.id,
        old=old, new=_snapshot(loan, settled), ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(loan)
    return serialize_loan(loan, txns)


@router.delete("/{loan_id}")
def delete_loan(
    loan_id: int,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    loan = _own_loan(db, uid, loan_id)
    txns = _loan_transactions(db, uid, [loan.id]).get(loan.id, [])
    if txns:
        raise HTTPException(
            status_code=409,
            detail="This loan has recorded repayments or receipts. Delete or reverse them first.",
        )
    settled = ZERO
    old = _snapshot(loan, settled)
    now = now_utc()
    loan.deleted_at = now
    loan.updated_at = now
    log_audit(
        db, uid, "loan.deleted", "loan", loan.id, old=old, ip_address=client_ip(request),
    )
    db.commit()
    return {"message": "Loan record deleted."}


@router.post("/{loan_id}/transactions", status_code=201)
def add_loan_transaction(
    loan_id: int,
    payload: LoanTransactionPayload,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    loan = _own_loan(db, uid, loan_id)
    txns = _loan_transactions(db, uid, [loan.id]).get(loan.id, [])
    settled = loan_settled_amount(loan, txns)
    outstanding = D(loan.original_amount) - settled
    if outstanding <= ZERO:
        raise HTTPException(status_code=400, detail="This loan is already fully settled.")
    amount = D(payload.amount)
    if amount > outstanding:
        raise HTTPException(
            status_code=400,
            detail=f"Amount cannot exceed the outstanding balance of Rs. {money(outstanding)}.",
        )
    tx_type = "repayment" if loan.loan_type == "borrowed" else "receipt"
    tx = LoanTransaction(
        user_id=uid,
        loan_id=loan.id,
        transaction_type=tx_type,
        amount=amount,
        transaction_date=payload.transaction_date,
        notes=(payload.notes or "").strip() or None,
    )
    db.add(tx)
    db.flush()
    new_settled = settled + amount
    loan.status = loan_status(loan.original_amount, new_settled)
    loan.updated_at = now_utc()
    log_audit(
        db, uid, "loan_transaction.created", "loan_transaction", tx.id,
        new={
            "loan_id": loan.id,
            "person_name": loan.person_name,
            "loan_type": loan.loan_type,
            "transaction_type": tx_type,
            "amount": money(amount),
            "transaction_date": iso(payload.transaction_date),
            "loan_status": loan.status,
            "outstanding_amount": money(max(D(loan.original_amount) - new_settled, ZERO)),
        },
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(loan)
    txns.append(tx)
    return serialize_loan(loan, txns)


@router.delete("/{loan_id}/transactions/{transaction_id}")
def delete_loan_transaction(
    loan_id: int,
    transaction_id: int,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    loan = _own_loan(db, uid, loan_id)
    tx = (
        db.query(LoanTransaction)
        .filter(
            LoanTransaction.id == transaction_id,
            LoanTransaction.loan_id == loan.id,
            LoanTransaction.user_id == uid,
            LoanTransaction.deleted_at.is_(None),
        )
        .first()
    )
    if tx is None:
        raise HTTPException(status_code=404, detail="Loan transaction not found.")
    old = {
        "loan_id": loan.id,
        "person_name": loan.person_name,
        "transaction_type": tx.transaction_type,
        "amount": money(tx.amount),
        "transaction_date": iso(tx.transaction_date),
    }
    tx.deleted_at = now_utc()
    db.flush()
    txns = _loan_transactions(db, uid, [loan.id]).get(loan.id, [])
    settled = loan_settled_amount(loan, txns)
    loan.status = loan_status(loan.original_amount, settled)
    loan.updated_at = now_utc()
    log_audit(
        db, uid, "loan_transaction.deleted", "loan_transaction", tx.id,
        old=old, new={"loan_status": loan.status, "outstanding_amount": money(max(D(loan.original_amount) - settled, ZERO))},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(loan)
    return serialize_loan(loan, txns)
