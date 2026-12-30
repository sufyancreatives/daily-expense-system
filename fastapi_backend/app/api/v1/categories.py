"""Income and expense categories (per-user, ownership-checked)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import AuthContext, client_ip, get_auth, now_utc
from app.models import (
    Expense,
    ExpenseCategory,
    Income,
    IncomeCategory,
    RecurringExpenseTemplate,
)
from app.schemas import (
    ExpenseCategoryCreate,
    ExpenseCategoryUpdate,
    IncomeCategoryCreate,
    IncomeCategoryUpdate,
)
from app.services.audit import log_audit
from app.services.serializers import serialize_expense_category, serialize_income_category

router = APIRouter(prefix="/categories", tags=["categories"])


@router.get("")
def list_categories(
    include_inactive: bool = False,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    income_q = db.query(IncomeCategory).filter(IncomeCategory.user_id == uid)
    fixed_q = db.query(ExpenseCategory).filter(ExpenseCategory.user_id == uid, ExpenseCategory.expense_type == "fixed")
    daily_q = db.query(ExpenseCategory).filter(ExpenseCategory.user_id == uid, ExpenseCategory.expense_type == "daily")
    if not include_inactive:
        income_q = income_q.filter(IncomeCategory.is_active.is_(True))
        fixed_q = fixed_q.filter(ExpenseCategory.is_active.is_(True))
        daily_q = daily_q.filter(ExpenseCategory.is_active.is_(True))
    income = [serialize_income_category(r) for r in income_q.order_by(IncomeCategory.name.asc()).all()]
    fixed = [serialize_expense_category(r) for r in fixed_q.order_by(ExpenseCategory.name.asc()).all()]
    daily = [serialize_expense_category(r) for r in daily_q.order_by(ExpenseCategory.name.asc()).all()]
    return {
        "income": income,
        "expense_fixed": fixed,
        "expense_daily": daily,
        "total": len(income) + len(fixed) + len(daily),
    }


# ---------------------------------------------------------------------------
# Income categories
# ---------------------------------------------------------------------------
@router.post("/income", status_code=201)
def create_income_category(
    payload: IncomeCategoryCreate,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    row = IncomeCategory(user_id=auth.user.id, name=payload.name, is_active=True)
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An income category with this name already exists.")
    log_audit(
        db, auth.user.id, "category.created", "income_category", row.id,
        new={"name": row.name, "is_active": True}, ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(row)
    return serialize_income_category(row)


def _own_income_category(db: Session, uid: int, category_id: int) -> IncomeCategory:
    row = (
        db.query(IncomeCategory)
        .filter(IncomeCategory.id == category_id, IncomeCategory.user_id == uid)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Income category not found.")
    return row


@router.put("/income/{category_id}")
def update_income_category(
    category_id: int,
    payload: IncomeCategoryUpdate,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    row = _own_income_category(db, auth.user.id, category_id)
    data = payload.model_dump(exclude_unset=True)
    old = {"name": row.name, "is_active": bool(row.is_active)}
    if data.get("name") is not None:
        row.name = data["name"]
    if data.get("is_active") is not None:
        row.is_active = bool(data["is_active"])
    row.updated_at = now_utc()
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An income category with this name already exists.")
    log_audit(
        db, auth.user.id, "category.updated", "income_category", row.id,
        old=old, new={"name": row.name, "is_active": bool(row.is_active)}, ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(row)
    return serialize_income_category(row)


@router.delete("/income/{category_id}")
def delete_income_category(
    category_id: int,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    row = _own_income_category(db, auth.user.id, category_id)
    in_use = (
        db.query(Income.id)
        .filter(Income.user_id == auth.user.id, Income.category_id == row.id)
        .first()
        is not None
    )
    if in_use:
        raise HTTPException(
            status_code=409,
            detail="This category is used by income records. Deactivate it instead of deleting it.",
        )
    old = {"name": row.name}
    db.delete(row)
    log_audit(
        db, auth.user.id, "category.deleted", "income_category", category_id,
        old=old, ip_address=client_ip(request),
    )
    db.commit()
    return {"message": "Income category deleted."}


# ---------------------------------------------------------------------------
# Expense categories (fixed / daily)
# ---------------------------------------------------------------------------
@router.post("/expense", status_code=201)
def create_expense_category(
    payload: ExpenseCategoryCreate,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    row = ExpenseCategory(
        user_id=auth.user.id,
        name=payload.name,
        expense_type=payload.expense_type,
        is_active=True,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An expense category with this name already exists.")
    log_audit(
        db, auth.user.id, "category.created", "expense_category", row.id,
        new={"name": row.name, "expense_type": row.expense_type, "is_active": True},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(row)
    return serialize_expense_category(row)


def _own_expense_category(db: Session, uid: int, category_id: int) -> ExpenseCategory:
    row = (
        db.query(ExpenseCategory)
        .filter(ExpenseCategory.id == category_id, ExpenseCategory.user_id == uid)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Expense category not found.")
    return row


def _expense_category_in_use(db: Session, uid: int, category_id: int) -> bool:
    if (
        db.query(Expense.id)
        .filter(Expense.user_id == uid, Expense.category_id == category_id)
        .first()
        is not None
    ):
        return True
    if (
        db.query(RecurringExpenseTemplate.id)
        .filter(
            RecurringExpenseTemplate.user_id == uid,
            RecurringExpenseTemplate.category_id == category_id,
        )
        .first()
        is not None
    ):
        return True
    return False


@router.put("/expense/{category_id}")
def update_expense_category(
    category_id: int,
    payload: ExpenseCategoryUpdate,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    row = _own_expense_category(db, auth.user.id, category_id)
    data = payload.model_dump(exclude_unset=True)
    old = {
        "name": row.name,
        "expense_type": row.expense_type,
        "is_active": bool(row.is_active),
    }
    new_type = data.get("expense_type")
    if new_type is not None and new_type != row.expense_type:
        if _expense_category_in_use(db, auth.user.id, row.id):
            raise HTTPException(
                status_code=409,
                detail="This category is already used by expenses or templates, so its type cannot be changed.",
            )
        row.expense_type = new_type
    if data.get("name") is not None:
        row.name = data["name"]
    if data.get("is_active") is not None:
        row.is_active = bool(data["is_active"])
    row.updated_at = now_utc()
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An expense category with this name already exists.")
    log_audit(
        db, auth.user.id, "category.updated", "expense_category", row.id,
        old=old,
        new={"name": row.name, "expense_type": row.expense_type, "is_active": bool(row.is_active)},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(row)
    return serialize_expense_category(row)


@router.delete("/expense/{category_id}")
def delete_expense_category(
    category_id: int,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    row = _own_expense_category(db, auth.user.id, category_id)
    if _expense_category_in_use(db, auth.user.id, row.id):
        raise HTTPException(
            status_code=409,
            detail="This category is used by expenses or recurring templates. Deactivate it instead of deleting it.",
        )
    old = {"name": row.name, "expense_type": row.expense_type}
    db.delete(row)
    log_audit(
        db, auth.user.id, "category.deleted", "expense_category", category_id,
        old=old, ip_address=client_ip(request),
    )
    db.commit()
    return {"message": "Expense category deleted."}
