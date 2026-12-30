"""Recurring fixed-expense templates, monthly fixed bills with partial payments, and daily expenses.

Every query is scoped by user_id; composite foreign keys also prevent cross-user
references at the database level.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import AuthContext, client_ip, get_auth, now_utc
from app.models import (
    Expense,
    ExpenseCategory,
    ExpensePayment,
    RecurringExpenseTemplate,
)
from app.schemas import (
    DailyExpensePayload,
    FixedBillPayload,
    GenerateExpensesRequest,
    MarkPaidPayload,
    PaymentPayload,
    TemplatePayload,
)
from app.services.audit import log_audit
from app.services.common import (
    D,
    ZERO,
    clamp_due_day,
    current_month,
    iso,
    local_today,
    money,
    month_bounds,
    month_label,
)
from app.services.serializers import serialize_bill, serialize_daily, serialize_template
from app.services.settings_store import get_user_settings

router = APIRouter(tags=["expenses"])


# ===========================================================================
# Recurring expense templates
# ===========================================================================
def _own_template(db: Session, uid: int, template_id: int) -> RecurringExpenseTemplate:
    row = (
        db.query(RecurringExpenseTemplate)
        .filter(RecurringExpenseTemplate.id == template_id, RecurringExpenseTemplate.user_id == uid)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Recurring expense template not found.")
    return row


def _fixed_category(
    db: Session, uid: int, category_id: int, require_active: bool = True
) -> ExpenseCategory:
    row = (
        db.query(ExpenseCategory)
        .filter(
            ExpenseCategory.id == category_id,
            ExpenseCategory.user_id == uid,
            ExpenseCategory.expense_type == "fixed",
        )
        .first()
    )
    if row is None:
        raise HTTPException(status_code=400, detail="Select a valid fixed expense category.")
    if require_active and not row.is_active:
        raise HTTPException(status_code=400, detail="Select an active fixed expense category.")
    return row


def _daily_category(
    db: Session, uid: int, category_id: int, require_active: bool = True
) -> ExpenseCategory:
    row = (
        db.query(ExpenseCategory)
        .filter(
            ExpenseCategory.id == category_id,
            ExpenseCategory.user_id == uid,
            ExpenseCategory.expense_type == "daily",
        )
        .first()
    )
    if row is None:
        raise HTTPException(status_code=400, detail="Select a valid daily expense category.")
    if require_active and not row.is_active:
        raise HTTPException(status_code=400, detail="Select an active daily expense category.")
    return row


def _category_name(db: Session, uid: int, category_id: int) -> str | None:
    row = (
        db.query(ExpenseCategory.name)
        .filter(ExpenseCategory.id == category_id, ExpenseCategory.user_id == uid)
        .first()
    )
    return row[0] if row else None


def _template_snapshot(row: RecurringExpenseTemplate) -> dict:
    return {
        "title": row.title,
        "category_id": row.category_id,
        "expected_amount": money(row.expected_amount),
        "due_day": row.due_day,
        "is_active": bool(row.is_active),
    }


@router.get("/expense-templates")
def list_templates(
    include_inactive: bool = True,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    q = db.query(RecurringExpenseTemplate).filter(RecurringExpenseTemplate.user_id == uid)
    if not include_inactive:
        q = q.filter(RecurringExpenseTemplate.is_active.is_(True))
    rows = q.order_by(RecurringExpenseTemplate.is_active.desc(), RecurringExpenseTemplate.title.asc()).all()
    names = dict(
        db.query(ExpenseCategory.id, ExpenseCategory.name).filter(ExpenseCategory.user_id == uid).all()
    )
    items = [serialize_template(r, names.get(r.category_id)) for r in rows]
    return {"items": items, "total": len(items)}


@router.post("/expense-templates", status_code=201)
def create_template(
    payload: TemplatePayload,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    category = _fixed_category(db, uid, payload.category_id)
    row = RecurringExpenseTemplate(
        user_id=uid,
        category_id=category.id,
        title=payload.title,
        expected_amount=D(payload.expected_amount),
        due_day=payload.due_day,
        is_active=payload.is_active,
    )
    db.add(row)
    db.flush()
    log_audit(
        db, uid, "expense_template.created", "expense_template", row.id,
        new=_template_snapshot(row), ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(row)
    return serialize_template(row, category.name)


@router.put("/expense-templates/{template_id}")
def update_template(
    template_id: int,
    payload: TemplatePayload,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    row = _own_template(db, uid, template_id)
    category = _fixed_category(db, uid, payload.category_id, require_active=payload.category_id != row.category_id)
    old = _template_snapshot(row)
    row.category_id = category.id
    row.title = payload.title
    row.expected_amount = D(payload.expected_amount)
    row.due_day = payload.due_day
    row.is_active = payload.is_active
    row.updated_at = now_utc()
    log_audit(
        db, uid, "expense_template.updated", "expense_template", row.id,
        old=old, new=_template_snapshot(row), ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(row)
    return serialize_template(row, category.name)


@router.delete("/expense-templates/{template_id}")
def delete_template(
    template_id: int,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    row = _own_template(db, uid, template_id)
    in_use = (
        db.query(Expense.id)
        .filter(Expense.user_id == uid, Expense.recurring_template_id == row.id)
        .first()
        is not None
    )
    if in_use:
        raise HTTPException(
            status_code=409,
            detail="This template has generated bills. Deactivate it instead of deleting it.",
        )
    old = _template_snapshot(row)
    db.delete(row)
    log_audit(
        db, uid, "expense_template.deleted", "expense_template", template_id,
        old=old, ip_address=client_ip(request),
    )
    db.commit()
    return {"message": "Recurring expense template deleted."}


@router.post("/expense-templates/generate")
def generate_expenses(
    payload: GenerateExpensesRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    """Explicitly generate monthly bills for active templates (never automatic)."""
    uid = auth.user.id
    month = payload.month
    month_bounds(month)
    if payload.template_id is not None:
        template = _own_template(db, uid, payload.template_id)
        if not template.is_active:
            raise HTTPException(status_code=400, detail="This recurring template is inactive.")
        templates = [template]
    else:
        templates = (
            db.query(RecurringExpenseTemplate)
            .filter(RecurringExpenseTemplate.user_id == uid, RecurringExpenseTemplate.is_active.is_(True))
            .order_by(RecurringExpenseTemplate.id.asc())
            .all()
        )

    existing_ids = {
        tid
        for (tid,) in db.query(Expense.recurring_template_id)
        .filter(
            Expense.user_id == uid,
            Expense.billing_month == month,
            Expense.recurring_template_id.isnot(None),
            Expense.deleted_at.is_(None),
        )
        .all()
    }
    created_items: list[dict] = []
    skipped: list[dict] = []
    names = dict(
        db.query(ExpenseCategory.id, ExpenseCategory.name).filter(ExpenseCategory.user_id == uid).all()
    )
    now = now_utc()
    for template in templates:
        if template.id in existing_ids:
            skipped.append({"template_id": template.id, "title": template.title, "reason": "already_generated"})
            continue
        due = clamp_due_day(month, template.due_day)
        bill = Expense(
            user_id=uid,
            category_id=template.category_id,
            recurring_template_id=template.id,
            title=template.title,
            expense_type="fixed",
            expected_amount=D(template.expected_amount),
            amount=D(template.expected_amount),
            billing_month=month,
            expense_date=due,
            due_date=due,
            status="unpaid",
            created_at=now,
            updated_at=now,
        )
        db.add(bill)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            # A concurrent request generated the bill; re-read and skip it.
            existing_ids = {
                tid
                for (tid,) in db.query(Expense.recurring_template_id)
                .filter(
                    Expense.user_id == uid,
                    Expense.billing_month == month,
                    Expense.recurring_template_id.isnot(None),
                    Expense.deleted_at.is_(None),
                )
                .all()
            }
            skipped.append({"template_id": template.id, "title": template.title, "reason": "already_generated"})
            continue
        log_audit(
            db, uid, "expense.generated", "expense", bill.id,
            new={"title": bill.title, "amount": money(bill.amount), "billing_month": month, "template_id": template.id},
            ip_address=client_ip(request),
        )
        db.commit()
        created_items.append(serialize_bill(bill, names.get(bill.category_id), []))
    return {
        "month": month,
        "month_label": month_label(month),
        "created_count": len(created_items),
        "skipped_count": len(skipped),
        "items": created_items,
        "skipped": skipped,
    }


# ===========================================================================
# Fixed bills + payments
# ===========================================================================
def _own_bill(db: Session, uid: int, bill_id: int) -> Expense:
    row = (
        db.query(Expense)
        .filter(
            Expense.id == bill_id,
            Expense.user_id == uid,
            Expense.expense_type == "fixed",
            Expense.deleted_at.is_(None),
        )
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Fixed expense bill not found.")
    return row


def _bill_payments(db: Session, uid: int, bill_ids: list[int]) -> dict[int, list[ExpensePayment]]:
    result: dict[int, list[ExpensePayment]] = {}
    if not bill_ids:
        return result
    rows = (
        db.query(ExpensePayment)
        .filter(
            ExpensePayment.user_id == uid,
            ExpensePayment.expense_id.in_(bill_ids),
            ExpensePayment.deleted_at.is_(None),
        )
        .order_by(ExpensePayment.payment_date.asc(), ExpensePayment.id.asc())
        .all()
    )
    for p in rows:
        result.setdefault(p.expense_id, []).append(p)
    return result


def _paid_amount(db: Session, uid: int, bill: Expense) -> Decimal:
    total = ZERO
    rows = (
        db.query(ExpensePayment.amount)
        .filter(
            ExpensePayment.user_id == uid,
            ExpensePayment.expense_id == bill.id,
            ExpensePayment.deleted_at.is_(None),
        )
        .all()
    )
    for (amt,) in rows:
        total += D(amt)
    return total


def _sync_bill_status(db: Session, uid: int, bill: Expense) -> None:
    paid = _paid_amount(db, uid, bill)
    if paid <= ZERO:
        bill.status = "unpaid"
    elif paid < D(bill.amount):
        bill.status = "partially_paid"
    else:
        bill.status = "paid"
    bill.updated_at = now_utc()


def _bill_detail(db: Session, uid: int, bill: Expense) -> dict:
    payments = _bill_payments(db, uid, [bill.id]).get(bill.id, [])
    return serialize_bill(bill, _category_name(db, uid, bill.category_id), payments)


def _bill_snapshot(db: Session, uid: int, bill: Expense) -> dict:
    return {
        "title": bill.title,
        "category_id": bill.category_id,
        "amount": money(bill.amount),
        "billing_month": bill.billing_month,
        "due_date": iso(bill.due_date),
        "notes": bill.notes,
        "template_id": bill.recurring_template_id,
        "paid_amount": money(_paid_amount(db, uid, bill)),
    }


def _month_bills(db: Session, uid: int, month: str) -> list[dict]:
    bills = (
        db.query(Expense)
        .filter(
            Expense.user_id == uid,
            Expense.expense_type == "fixed",
            Expense.deleted_at.is_(None),
            Expense.billing_month == month,
        )
        .order_by(Expense.due_date.asc(), Expense.id.asc())
        .all()
    )
    payments = _bill_payments(db, uid, [b.id for b in bills])
    names = dict(
        db.query(ExpenseCategory.id, ExpenseCategory.name).filter(ExpenseCategory.user_id == uid).all()
    )
    return [serialize_bill(b, names.get(b.category_id), payments.get(b.id, [])) for b in bills]


@router.get("/fixed-expenses")
def list_fixed_expenses(
    month: str | None = None,
    search: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    category_id: int | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    us = get_user_settings(db, uid)
    month = month or current_month(us.get("timezone"))
    month_bounds(month)
    items = _month_bills(db, uid, month)

    billed = sum((D(b["amount"]) for b in items), ZERO)
    paid = sum((min(D(b["paid_amount"]), D(b["amount"])) for b in items), ZERO)
    unpaid = sum((D(b["remaining_amount"]) for b in items), ZERO)

    filtered = items
    if search and search.strip():
        term = search.strip().lower()
        filtered = [b for b in filtered if term in (b["title"] or "").lower()]
    if category_id:
        filtered = [b for b in filtered if b["category_id"] == category_id]
    if status_filter and status_filter in ("unpaid", "partially_paid", "paid"):
        filtered = [b for b in filtered if b["status"] == status_filter]

    total = len(filtered)
    start = (page - 1) * page_size
    return {
        "month": month,
        "month_label": month_label(month),
        "items": filtered[start : start + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
        "totals": {
            "billed": money(billed),
            "paid": money(paid),
            "unpaid": money(unpaid),
        },
    }


@router.post("/fixed-expenses", status_code=201)
def create_fixed_bill(
    payload: FixedBillPayload,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    category = _fixed_category(db, uid, payload.category_id)
    month_bounds(payload.billing_month)
    due = payload.due_date or clamp_due_day(payload.billing_month, 1)
    now = now_utc()
    bill = Expense(
        user_id=uid,
        category_id=category.id,
        recurring_template_id=None,
        title=payload.title,
        expense_type="fixed",
        expected_amount=D(payload.amount),
        amount=D(payload.amount),
        billing_month=payload.billing_month,
        expense_date=due,
        due_date=due,
        status="unpaid",
        notes=(payload.notes or "").strip() or None,
        created_at=now,
        updated_at=now,
    )
    db.add(bill)
    db.flush()
    log_audit(
        db, uid, "expense.created", "expense", bill.id,
        new=_bill_snapshot(db, uid, bill), ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(bill)
    return _bill_detail(db, uid, bill)


@router.put("/fixed-expenses/{bill_id}")
def update_fixed_bill(
    bill_id: int,
    payload: FixedBillPayload,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    bill = _own_bill(db, uid, bill_id)
    category = _fixed_category(db, uid, payload.category_id, require_active=payload.category_id != bill.category_id)
    month_bounds(payload.billing_month)
    paid = _paid_amount(db, uid, bill)
    if D(payload.amount) < paid:
        raise HTTPException(
            status_code=400,
            detail=f"Amount cannot be less than the amount already paid (Rs. {money(paid)}).",
        )
    old = _bill_snapshot(db, uid, bill)
    bill.category_id = category.id
    bill.title = payload.title
    bill.amount = D(payload.amount)
    bill.billing_month = payload.billing_month
    bill.due_date = payload.due_date
    bill.expense_date = payload.due_date or clamp_due_day(payload.billing_month, 1)
    bill.notes = (payload.notes or "").strip() or None
    bill.updated_at = now_utc()
    _sync_bill_status(db, uid, bill)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A recurring bill for this template already exists in that month.",
        )
    log_audit(
        db, uid, "expense.updated", "expense", bill.id,
        old=old, new=_bill_snapshot(db, uid, bill), ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(bill)
    return _bill_detail(db, uid, bill)


@router.delete("/fixed-expenses/{bill_id}")
def delete_fixed_bill(
    bill_id: int,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    bill = _own_bill(db, uid, bill_id)
    old = _bill_snapshot(db, uid, bill)
    now = now_utc()
    # Detach deleted generated bills from the template so the month can be generated again.
    bill.recurring_template_id = None
    bill.deleted_at = now
    bill.updated_at = now
    log_audit(
        db, uid, "expense.deleted", "expense", bill.id, old=old, ip_address=client_ip(request),
    )
    db.commit()
    return {"message": "Fixed expense bill deleted."}


@router.post("/fixed-expenses/{bill_id}/payments", status_code=201)
def add_payment(
    bill_id: int,
    payload: PaymentPayload,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    bill = _own_bill(db, uid, bill_id)
    paid = _paid_amount(db, uid, bill)
    remaining = D(bill.amount) - paid
    if remaining <= ZERO:
        raise HTTPException(status_code=400, detail="This bill is already fully paid.")
    amount = D(payload.amount)
    if amount > remaining:
        raise HTTPException(
            status_code=400,
            detail=f"Payment cannot exceed the remaining balance of Rs. {money(remaining)}.",
        )
    payment = ExpensePayment(
        user_id=uid,
        expense_id=bill.id,
        amount=amount,
        payment_date=payload.payment_date,
        notes=(payload.notes or "").strip() or None,
    )
    db.add(payment)
    db.flush()
    _sync_bill_status(db, uid, bill)
    log_audit(
        db, uid, "expense_payment.created", "expense_payment", payment.id,
        new={
            "expense_id": bill.id,
            "amount": money(amount),
            "payment_date": iso(payload.payment_date),
            "bill_status": bill.status,
        },
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(bill)
    return _bill_detail(db, uid, bill)


@router.delete("/fixed-expenses/{bill_id}/payments/{payment_id}")
def delete_payment(
    bill_id: int,
    payment_id: int,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    bill = _own_bill(db, uid, bill_id)
    payment = (
        db.query(ExpensePayment)
        .filter(
            ExpensePayment.id == payment_id,
            ExpensePayment.expense_id == bill.id,
            ExpensePayment.user_id == uid,
            ExpensePayment.deleted_at.is_(None),
        )
        .first()
    )
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found.")
    old = {
        "expense_id": bill.id,
        "amount": money(payment.amount),
        "payment_date": iso(payment.payment_date),
    }
    payment.deleted_at = now_utc()
    db.flush()
    _sync_bill_status(db, uid, bill)
    log_audit(
        db, uid, "expense_payment.deleted", "expense_payment", payment.id,
        old=old, new={"bill_status": bill.status}, ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(bill)
    return _bill_detail(db, uid, bill)


@router.post("/fixed-expenses/{bill_id}/mark-paid")
def mark_bill_paid(
    bill_id: int,
    payload: MarkPaidPayload,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    bill = _own_bill(db, uid, bill_id)
    paid = _paid_amount(db, uid, bill)
    remaining = D(bill.amount) - paid
    if remaining <= ZERO:
        raise HTTPException(status_code=400, detail="This bill is already fully paid.")
    us = get_user_settings(db, uid)
    pay_date = payload.payment_date or local_today(us.get("timezone"))
    payment = ExpensePayment(
        user_id=uid,
        expense_id=bill.id,
        amount=remaining,
        payment_date=pay_date,
        notes=(payload.notes or "").strip() or "Marked as fully paid",
    )
    db.add(payment)
    db.flush()
    _sync_bill_status(db, uid, bill)
    log_audit(
        db, uid, "expense.marked_paid", "expense", bill.id,
        new={"payment_amount": money(remaining), "payment_date": iso(pay_date), "status": bill.status},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(bill)
    return _bill_detail(db, uid, bill)


@router.post("/fixed-expenses/{bill_id}/mark-unpaid")
def mark_bill_unpaid(
    bill_id: int,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    bill = _own_bill(db, uid, bill_id)
    payments = (
        db.query(ExpensePayment)
        .filter(
            ExpensePayment.user_id == uid,
            ExpensePayment.expense_id == bill.id,
            ExpensePayment.deleted_at.is_(None),
        )
        .all()
    )
    if not payments:
        raise HTTPException(status_code=400, detail="This bill is already unpaid.")
    now = now_utc()
    reversed_total = sum((D(p.amount) for p in payments), ZERO)
    for p in payments:
        p.deleted_at = now
    db.flush()
    _sync_bill_status(db, uid, bill)
    log_audit(
        db, uid, "expense.marked_unpaid", "expense", bill.id,
        old={"reversed_payments": len(payments), "reversed_amount": money(reversed_total)},
        new={"status": "unpaid"},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(bill)
    return _bill_detail(db, uid, bill)


# ===========================================================================
# Daily / extra expenses
# ===========================================================================
def _own_daily(db: Session, uid: int, expense_id: int) -> Expense:
    row = (
        db.query(Expense)
        .filter(
            Expense.id == expense_id,
            Expense.user_id == uid,
            Expense.expense_type == "daily",
            Expense.deleted_at.is_(None),
        )
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Daily expense not found.")
    return row


def _daily_snapshot(row: Expense) -> dict:
    return {
        "title": row.title,
        "amount": money(row.amount),
        "expense_date": iso(row.expense_date),
        "category_id": row.category_id,
        "notes": row.notes,
    }


def _daily_sum_range(db: Session, uid: int, start: date | None, end: date | None) -> Decimal:
    q = db.query(Expense.amount).filter(
        Expense.user_id == uid,
        Expense.expense_type == "daily",
        Expense.deleted_at.is_(None),
    )
    if start is not None:
        q = q.filter(Expense.expense_date >= start)
    if end is not None:
        q = q.filter(Expense.expense_date <= end)
    return sum((D(a) for (a,) in q.all()), ZERO)


@router.get("/daily-expenses")
def list_daily_expenses(
    month: str | None = None,
    search: str | None = None,
    category_id: int | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    us = get_user_settings(db, uid)
    month = month or current_month(us.get("timezone"))
    start, nxt = month_bounds(month)

    base = [
        Expense.user_id == uid,
        Expense.expense_type == "daily",
        Expense.deleted_at.is_(None),
        Expense.expense_date >= start,
        Expense.expense_date < nxt,
    ]
    filters = list(base)
    if search and search.strip():
        term = f"%{search.strip()}%"
        filters.append(or_(Expense.title.like(term), Expense.notes.like(term)))
    if category_id:
        filters.append(Expense.category_id == category_id)

    total = db.query(Expense.id).filter(*filters).count()
    rows = (
        db.query(Expense, ExpenseCategory.name)
        .outerjoin(
            ExpenseCategory,
            (ExpenseCategory.id == Expense.category_id) & (ExpenseCategory.user_id == Expense.user_id),
        )
        .filter(*filters)
        .order_by(Expense.expense_date.desc(), Expense.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    month_total = sum(
        (D(a) for (a,) in db.query(Expense.amount).filter(*base).all()), ZERO
    )
    today = local_today(us.get("timezone"))
    week_total = _daily_sum_range(db, uid, today - timedelta(days=6), today)
    today_total = _daily_sum_range(db, uid, today, today)
    filtered_total = sum((D(a) for (a,) in db.query(Expense.amount).filter(*filters).all()), ZERO)

    return {
        "month": month,
        "month_label": month_label(month),
        "items": [serialize_daily(exp, cat) for exp, cat in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "totals": {
            "month": money(month_total),
            "filtered": money(filtered_total),
            "week": money(week_total),
            "today": money(today_total),
        },
    }


@router.post("/daily-expenses", status_code=201)
def create_daily_expense(
    payload: DailyExpensePayload,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    category = _daily_category(db, uid, payload.category_id)
    row = Expense(
        user_id=uid,
        category_id=category.id,
        recurring_template_id=None,
        title=payload.title,
        expense_type="daily",
        amount=D(payload.amount),
        expense_date=payload.expense_date,
        status="paid",
        notes=(payload.notes or "").strip() or None,
    )
    db.add(row)
    db.flush()
    log_audit(
        db, uid, "daily_expense.created", "expense", row.id,
        new=_daily_snapshot(row), ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(row)
    return serialize_daily(row, category.name)


@router.put("/daily-expenses/{expense_id}")
def update_daily_expense(
    expense_id: int,
    payload: DailyExpensePayload,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    row = _own_daily(db, uid, expense_id)
    category = _daily_category(db, uid, payload.category_id, require_active=payload.category_id != row.category_id)
    old = _daily_snapshot(row)
    row.title = payload.title
    row.amount = D(payload.amount)
    row.expense_date = payload.expense_date
    row.category_id = category.id
    row.notes = (payload.notes or "").strip() or None
    row.updated_at = now_utc()
    log_audit(
        db, uid, "daily_expense.updated", "expense", row.id,
        old=old, new=_daily_snapshot(row), ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(row)
    return serialize_daily(row, category.name)


@router.delete("/daily-expenses/{expense_id}")
def delete_daily_expense(
    expense_id: int,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    row = _own_daily(db, uid, expense_id)
    old = _daily_snapshot(row)
    row.deleted_at = now_utc()
    row.updated_at = now_utc()
    log_audit(
        db, uid, "daily_expense.deleted", "expense", row.id,
        old=old, ip_address=client_ip(request),
    )
    db.commit()
    return {"message": "Daily expense deleted."}
