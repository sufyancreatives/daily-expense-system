"""Income records (regular and extra) - per-user, ownership enforced on every query."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import AuthContext, client_ip, get_auth, now_utc
from app.models import Income, IncomeCategory
from app.schemas import IncomePayload
from app.services.audit import log_audit
from app.services.calc import loan_principal_sum
from app.services.common import (
    D,
    ZERO,
    current_month,
    current_year,
    money,
    month_bounds,
)
from app.services.serializers import serialize_income
from app.services.settings_store import get_user_settings

router = APIRouter(prefix="/income", tags=["income"])


def _own_income(db: Session, uid: int, income_id: int) -> Income:
    row = (
        db.query(Income)
        .filter(Income.id == income_id, Income.user_id == uid, Income.deleted_at.is_(None))
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Income record not found.")
    return row


def _snapshot(row: Income) -> dict:
    return {
        "title": row.title,
        "amount": money(row.amount),
        "income_type": row.income_type,
        "category_id": row.category_id,
        "received_date": row.received_date.isoformat() if row.received_date else None,
        "description": row.description,
    }


@router.get("")
def list_income(
    month: str | None = None,
    year: int | None = Query(default=None, ge=2000, le=2100),
    search: str | None = None,
    category_id: int | None = None,
    income_type: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    us = get_user_settings(db, uid)
    filters = [Income.user_id == uid, Income.deleted_at.is_(None)]

    period_start: date | None = None
    period_end: date | None = None
    if date_from or date_to:
        if date_from:
            filters.append(Income.received_date >= date_from)
            period_start = date_from
        if date_to:
            filters.append(Income.received_date <= date_to)
            period_end = date_to + timedelta(days=1)
    elif month:
        start, nxt = month_bounds(month)
        filters.append(Income.received_date >= start)
        filters.append(Income.received_date < nxt)
        period_start, period_end = start, nxt
    elif year:
        start = date(year, 1, 1)
        nxt = date(year + 1, 1, 1)
        filters.append(Income.received_date >= start)
        filters.append(Income.received_date < nxt)
        period_start, period_end = start, nxt
    else:
        month = current_month(us.get("timezone"))
        start, nxt = month_bounds(month)
        filters.append(Income.received_date >= start)
        filters.append(Income.received_date < nxt)
        period_start, period_end = start, nxt

    if search and search.strip():
        term = f"%{search.strip()}%"
        filters.append(or_(Income.title.like(term), Income.description.like(term)))
    if category_id:
        filters.append(Income.category_id == category_id)
    if income_type:
        if income_type not in ("regular", "extra"):
            raise HTTPException(status_code=400, detail="Invalid income type filter.")
        filters.append(Income.income_type == income_type)

    total = db.query(Income.id).filter(*filters).count()
    rows = (
        db.query(Income, IncomeCategory.name)
        .outerjoin(
            IncomeCategory,
            (IncomeCategory.id == Income.category_id) & (IncomeCategory.user_id == Income.user_id),
        )
        .filter(*filters)
        .order_by(Income.received_date.desc(), Income.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    totals_rows = (
        db.query(Income.income_type, Income.amount)
        .filter(*filters)
        .all()
    )
    regular = sum((D(a) for t, a in totals_rows if t == "regular"), ZERO)
    extra = sum((D(a) for t, a in totals_rows if t == "extra"), ZERO)
    # Total income includes lent money for the selected period. Search/type/
    # category filters apply to income rows only, so they suppress the lent
    # component rather than mixing unrelated loans into a filtered income list.
    has_row_filters = bool((search and search.strip()) or category_id or income_type)
    lent_money = ZERO if has_row_filters else loan_principal_sum(db, uid, "lent", period_start, period_end)
    total_income = regular + extra + lent_money
    items = [serialize_income(row, cat_name) for row, cat_name in rows]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "month": month if not (date_from or date_to or year) else None,
        "totals": {
            "regular_income": money(regular),
            "extra_income": money(extra),
            "lent_money": money(lent_money),
            "total_income": money(total_income),
        },
    }


@router.post("", status_code=201)
def create_income(
    payload: IncomePayload,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    category = (
        db.query(IncomeCategory)
        .filter(
            IncomeCategory.id == payload.category_id,
            IncomeCategory.user_id == uid,
            IncomeCategory.is_active.is_(True),
        )
        .first()
    )
    if category is None:
        raise HTTPException(status_code=400, detail="Select an active income category.")
    description = (payload.description or "").strip() or None
    row = Income(
        user_id=uid,
        category_id=category.id,
        title=payload.title,
        amount=D(payload.amount),
        income_type=payload.income_type,
        received_date=payload.received_date,
        description=description,
    )
    db.add(row)
    db.flush()
    log_audit(
        db, uid, "income.created", "income", row.id, new=_snapshot(row), ip_address=client_ip(request)
    )
    db.commit()
    db.refresh(row)
    return serialize_income(row, category.name)


@router.put("/{income_id}")
def update_income(
    income_id: int,
    payload: IncomePayload,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    row = _own_income(db, uid, income_id)
    category = (
        db.query(IncomeCategory)
        .filter(IncomeCategory.id == payload.category_id, IncomeCategory.user_id == uid)
        .first()
    )
    if category is None:
        raise HTTPException(status_code=400, detail="Select a valid income category.")
    if not category.is_active and category.id != row.category_id:
        raise HTTPException(status_code=400, detail="Select an active income category.")
    old = _snapshot(row)
    row.title = payload.title
    row.amount = D(payload.amount)
    row.income_type = payload.income_type
    row.received_date = payload.received_date
    row.category_id = category.id
    row.description = (payload.description or "").strip() or None
    row.updated_at = now_utc()
    log_audit(
        db, uid, "income.updated", "income", row.id, old=old, new=_snapshot(row), ip_address=client_ip(request)
    )
    db.commit()
    db.refresh(row)
    return serialize_income(row, category.name)


@router.delete("/{income_id}")
def delete_income(
    income_id: int,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    row = _own_income(db, uid, income_id)
    old = _snapshot(row)
    row.deleted_at = now_utc()
    row.updated_at = now_utc()
    log_audit(
        db, uid, "income.deleted", "income", row.id, old=old, ip_address=client_ip(request)
    )
    db.commit()
    return {"message": "Income record deleted."}
