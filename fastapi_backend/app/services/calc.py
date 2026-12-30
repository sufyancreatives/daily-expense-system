"""Financial calculation engine (all tenant-scoped by user_id).

Rules (applied consistently to dashboard, reports, history and exports):
- total_income = regular income + extra income + lent money (original lent principal)
- total_expenses = daily/extra expenses + fixed monthly expenses (bills for the
  month) + borrowed money (original borrowed principal)
- remaining_balance = total_income - total_expenses
- Repayments of borrowed money and returns/receipts of lent money are tracked
  separately. They update loan outstanding balances but never create new income
  or expenses, and they never change the original loan principal.
- net_cash_flow is kept as a backwards-compatible alias of remaining_balance.
- available_balance = opening balance (if configured) + cumulative remaining
  balance through the end of the selected month. If no opening balance is
  configured the API reports the cumulative balance without inventing an opening
  balance.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func
from sqlalchemy.orm import Session

from app.models import (
    Expense,
    ExpenseCategory,
    ExpensePayment,
    Income,
    IncomeCategory,
    Loan,
    LoanTransaction,
    User,
)
from app.services.common import (
    D,
    ZERO,
    add_months,
    current_month,
    iso,
    last_months,
    month_bounds,
    month_label,
    money,
)
from app.services.serializers import (
    loan_settled_amount,
    loan_status,
    serialize_bill,
    serialize_daily,
    serialize_income,
    serialize_loan,
    serialize_loan_transaction,
)
from app.services.settings_store import get_user_settings


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _sum_query(query) -> Decimal:
    return D(query.scalar() or 0)


# ---------------------------------------------------------------------------
# Atomic sums
# ---------------------------------------------------------------------------
def _income_split(db: Session, uid: int, start: date, end: date) -> tuple[Decimal, Decimal]:
    rows = (
        db.query(Income.income_type, func.coalesce(func.sum(Income.amount), 0))
        .filter(
            Income.user_id == uid,
            Income.deleted_at.is_(None),
            Income.received_date >= start,
            Income.received_date < end,
        )
        .group_by(Income.income_type)
        .all()
    )
    regular = extra = ZERO
    for itype, total in rows:
        if itype == "regular":
            regular = D(total)
        elif itype == "extra":
            extra = D(total)
    return regular, extra


def _daily_sum(db: Session, uid: int, start: date | None = None, end: date | None = None) -> Decimal:
    q = db.query(func.coalesce(func.sum(Expense.amount), 0)).filter(
        Expense.user_id == uid,
        Expense.expense_type == "daily",
        Expense.deleted_at.is_(None),
    )
    if start is not None:
        q = q.filter(Expense.expense_date >= start)
    if end is not None:
        q = q.filter(Expense.expense_date < end)
    return _sum_query(q)


def _payments_sum(db: Session, uid: int, start: date | None = None, end: date | None = None) -> Decimal:
    q = (
        db.query(func.coalesce(func.sum(ExpensePayment.amount), 0))
        .join(
            Expense,
            and_(Expense.id == ExpensePayment.expense_id, Expense.user_id == ExpensePayment.user_id),
        )
        .filter(
            ExpensePayment.user_id == uid,
            ExpensePayment.deleted_at.is_(None),
            Expense.expense_type == "fixed",
            Expense.deleted_at.is_(None),
        )
    )
    if start is not None:
        q = q.filter(ExpensePayment.payment_date >= start)
    if end is not None:
        q = q.filter(ExpensePayment.payment_date < end)
    return _sum_query(q)


def loan_principal_sum(
    db: Session,
    uid: int,
    loan_type: str,
    start: date | None = None,
    end: date | None = None,
) -> Decimal:
    """Original principal of active loans of one type, by loan_date.

    Returns/repayments are deliberately ignored: they only settle the loan's
    outstanding balance and never change the original lending/borrowing amount.
    """
    q = db.query(func.coalesce(func.sum(Loan.original_amount), 0)).filter(
        Loan.user_id == uid,
        Loan.deleted_at.is_(None),
        Loan.loan_type == loan_type,
    )
    if start is not None:
        q = q.filter(Loan.loan_date >= start)
    if end is not None:
        q = q.filter(Loan.loan_date < end)
    return _sum_query(q)


def _fixed_billed_sum(
    db: Session,
    uid: int,
    month: str | None = None,
    before_month: str | None = None,
) -> Decimal:
    q = db.query(func.coalesce(func.sum(Expense.amount), 0)).filter(
        Expense.user_id == uid,
        Expense.expense_type == "fixed",
        Expense.deleted_at.is_(None),
        Expense.billing_month.isnot(None),
    )
    if month is not None:
        q = q.filter(Expense.billing_month == month)
    if before_month is not None:
        q = q.filter(Expense.billing_month < before_month)
    return _sum_query(q)


def _loan_tx_sum(
    db: Session,
    uid: int,
    tx_type: str,
    loan_type: str,
    start: date | None = None,
    end: date | None = None,
) -> Decimal:
    q = (
        db.query(func.coalesce(func.sum(LoanTransaction.amount), 0))
        .join(
            Loan,
            and_(Loan.id == LoanTransaction.loan_id, Loan.user_id == LoanTransaction.user_id),
        )
        .filter(
            LoanTransaction.user_id == uid,
            LoanTransaction.deleted_at.is_(None),
            LoanTransaction.transaction_type == tx_type,
            Loan.deleted_at.is_(None),
            Loan.loan_type == loan_type,
        )
    )
    if start is not None:
        q = q.filter(LoanTransaction.transaction_date >= start)
    if end is not None:
        q = q.filter(LoanTransaction.transaction_date < end)
    return _sum_query(q)


# ---------------------------------------------------------------------------
# Core monthly figures
# ---------------------------------------------------------------------------
def core_month_raw(db: Session, uid: int, month: str) -> dict[str, Decimal]:
    start, nxt = month_bounds(month)
    regular, extra = _income_split(db, uid, start, nxt)
    lent_money = loan_principal_sum(db, uid, "lent", start, nxt)
    borrowed_money = loan_principal_sum(db, uid, "borrowed", start, nxt)
    total_income = regular + extra + lent_money
    fixed_paid = _payments_sum(db, uid, start, nxt)
    daily = _daily_sum(db, uid, start, nxt)

    bills = (
        db.query(Expense)
        .filter(
            Expense.user_id == uid,
            Expense.expense_type == "fixed",
            Expense.deleted_at.is_(None),
            Expense.billing_month == month,
        )
        .all()
    )
    bill_ids = [b.id for b in bills]
    paid_by_bill: dict[int, Decimal] = {}
    if bill_ids:
        rows = (
            db.query(ExpensePayment.expense_id, func.coalesce(func.sum(ExpensePayment.amount), 0))
            .filter(
                ExpensePayment.user_id == uid,
                ExpensePayment.expense_id.in_(bill_ids),
                ExpensePayment.deleted_at.is_(None),
            )
            .group_by(ExpensePayment.expense_id)
            .all()
        )
        paid_by_bill = {int(eid): D(total) for eid, total in rows}
    billed = sum((D(b.amount) for b in bills), ZERO)
    unpaid = sum(
        (max(D(b.amount) - paid_by_bill.get(b.id, ZERO), ZERO) for b in bills),
        ZERO,
    )

    # Fixed monthly expenses are the bills belonging to this month (billed),
    # not only the cash payments made against them. Payments remain reported
    # separately for payment tracking and loan/repayment rules.
    total_expenses = daily + billed + borrowed_money
    remaining_balance = total_income - total_expenses

    repayments = _loan_tx_sum(db, uid, "repayment", "borrowed", start, nxt)
    receipts = _loan_tx_sum(db, uid, "receipt", "lent", start, nxt)

    return {
        "regular_income": regular,
        "extra_income": extra,
        "lent_money": lent_money,
        "total_income": total_income,
        "fixed_expenses_paid": fixed_paid,
        "fixed_expenses_billed": billed,
        "unpaid_fixed_bills": unpaid,
        "daily_expenses": daily,
        "borrowed_money": borrowed_money,
        "total_expenses": total_expenses,
        "remaining_balance": remaining_balance,
        "borrowing_repayments_made": repayments,
        "lending_receipts_received": receipts,
        # Backwards-compatible key: the new balance calculation is the main
        # "net" figure everywhere in the app.
        "net_cash_flow": remaining_balance,
    }


_CORE_MONEY_KEYS = (
    "regular_income",
    "extra_income",
    "lent_money",
    "total_income",
    "fixed_expenses_paid",
    "fixed_expenses_billed",
    "unpaid_fixed_bills",
    "daily_expenses",
    "borrowed_money",
    "total_expenses",
    "remaining_balance",
    "borrowing_repayments_made",
    "lending_receipts_received",
    "net_cash_flow",
)


def _serialize_core(core: dict[str, Decimal]) -> dict[str, str]:
    return {key: money(core[key]) for key in _CORE_MONEY_KEYS}


def cumulative_net_before(db: Session, uid: int, start: date) -> Decimal:
    """Cumulative remaining balance (new rules) strictly before `start`."""
    income = _sum_query(
        db.query(func.coalesce(func.sum(Income.amount), 0)).filter(
            Income.user_id == uid, Income.deleted_at.is_(None), Income.received_date < start
        )
    )
    lent_before = loan_principal_sum(db, uid, "lent", end=start)
    borrowed_before = loan_principal_sum(db, uid, "borrowed", end=start)
    daily = _daily_sum(db, uid, end=start)
    billed_before = _fixed_billed_sum(db, uid, before_month=f"{start.year:04d}-{start.month:02d}")
    return income + lent_before - daily - billed_before - borrowed_before


def overall_loan_totals(db: Session, uid: int) -> dict[str, Decimal]:
    loans = db.query(Loan).filter(Loan.user_id == uid, Loan.deleted_at.is_(None)).all()
    txns = (
        db.query(LoanTransaction)
        .filter(LoanTransaction.user_id == uid, LoanTransaction.deleted_at.is_(None))
        .all()
    )
    settled_by_loan: dict[int, Decimal] = {}
    for tx in txns:
        settled_by_loan[tx.loan_id] = settled_by_loan.get(tx.loan_id, ZERO) + D(tx.amount)

    borrowed_original = lent_original = ZERO
    borrowed_settled = lent_settled = ZERO
    for loan in loans:
        settled = settled_by_loan.get(loan.id, ZERO)
        if loan.loan_type == "borrowed":
            borrowed_original += D(loan.original_amount)
            borrowed_settled += settled
        elif loan.loan_type == "lent":
            lent_original += D(loan.original_amount)
            lent_settled += settled
    return {
        "borrowed_original": borrowed_original,
        "borrowed_settled": borrowed_settled,
        "borrowed_outstanding": max(borrowed_original - borrowed_settled, ZERO),
        "lent_original": lent_original,
        "lent_settled": lent_settled,
        "lent_outstanding": max(lent_original - lent_settled, ZERO),
    }


def month_summary(db: Session, uid: int, month: str, user_settings: dict | None = None) -> dict[str, Any]:
    us = user_settings if user_settings is not None else get_user_settings(db, uid)
    core = core_month_raw(db, uid, month)
    start, _ = month_bounds(month)

    opening_raw = us.get("opening_balance")
    opening_balance = D(opening_raw) if opening_raw is not None else None
    cum_before = cumulative_net_before(db, uid, start)
    base = opening_balance if opening_balance is not None else ZERO
    month_opening = base + cum_before
    closing = month_opening + core["remaining_balance"]
    available = (opening_balance + cum_before + core["remaining_balance"]) if opening_balance is not None else None

    loans = overall_loan_totals(db, uid)

    result: dict[str, Any] = {
        "month": month,
        "month_label": month_label(month),
        "opening_balance_configured": opening_balance is not None,
        "opening_balance": money(opening_balance if opening_balance is not None else ZERO),
        "month_opening_balance": money(month_opening),
        "available_balance": money(available) if available is not None else None,
        "closing_cash_balance": money(closing),
        "cumulative_net_cash_flow": money(cum_before + core["net_cash_flow"]),
        "borrowed_total_original": money(loans["borrowed_original"]),
        "borrowed_total_settled": money(loans["borrowed_settled"]),
        "borrowed_total_outstanding": money(loans["borrowed_outstanding"]),
        "lent_total_original": money(loans["lent_original"]),
        "lent_total_settled": money(loans["lent_settled"]),
        "lent_total_outstanding": money(loans["lent_outstanding"]),
    }
    result.update(_serialize_core(core))
    return result


# ---------------------------------------------------------------------------
# Category breakdowns
# ---------------------------------------------------------------------------
def expense_category_breakdown(db: Session, uid: int, start: date, end: date) -> list[dict]:
    fixed_rows = (
        db.query(
            ExpenseCategory.id,
            ExpenseCategory.name,
            func.coalesce(func.sum(ExpensePayment.amount), 0),
        )
        .join(
            Expense,
            and_(Expense.category_id == ExpenseCategory.id, Expense.user_id == ExpenseCategory.user_id),
        )
        .join(
            ExpensePayment,
            and_(ExpensePayment.expense_id == Expense.id, ExpensePayment.user_id == Expense.user_id),
        )
        .filter(
            ExpenseCategory.user_id == uid,
            ExpensePayment.user_id == uid,
            ExpensePayment.deleted_at.is_(None),
            ExpensePayment.payment_date >= start,
            ExpensePayment.payment_date < end,
            Expense.expense_type == "fixed",
            Expense.deleted_at.is_(None),
        )
        .group_by(ExpenseCategory.id, ExpenseCategory.name)
        .all()
    )
    daily_rows = (
        db.query(
            ExpenseCategory.id,
            ExpenseCategory.name,
            func.coalesce(func.sum(Expense.amount), 0),
        )
        .join(
            Expense,
            and_(Expense.category_id == ExpenseCategory.id, Expense.user_id == ExpenseCategory.user_id),
        )
        .filter(
            ExpenseCategory.user_id == uid,
            Expense.user_id == uid,
            Expense.expense_type == "daily",
            Expense.deleted_at.is_(None),
            Expense.expense_date >= start,
            Expense.expense_date < end,
        )
        .group_by(ExpenseCategory.id, ExpenseCategory.name)
        .all()
    )
    items: list[dict] = []
    for cid, name, total in fixed_rows:
        if D(total) > ZERO:
            items.append({"category_id": int(cid), "name": name, "type": "fixed", "amount": money(total)})
    for cid, name, total in daily_rows:
        if D(total) > ZERO:
            items.append({"category_id": int(cid), "name": name, "type": "daily", "amount": money(total)})
    items.sort(key=lambda x: D(x["amount"]), reverse=True)
    return items


def income_category_breakdown(db: Session, uid: int, start: date, end: date) -> list[dict]:
    rows = (
        db.query(
            IncomeCategory.id,
            IncomeCategory.name,
            func.coalesce(func.sum(Income.amount), 0),
        )
        .join(Income, and_(Income.category_id == IncomeCategory.id, Income.user_id == IncomeCategory.user_id))
        .filter(
            IncomeCategory.user_id == uid,
            Income.user_id == uid,
            Income.deleted_at.is_(None),
            Income.received_date >= start,
            Income.received_date < end,
        )
        .group_by(IncomeCategory.id, IncomeCategory.name)
        .all()
    )
    items = [
        {"category_id": int(cid), "name": name, "amount": money(total)}
        for cid, name, total in rows
        if D(total) > ZERO
    ]
    items.sort(key=lambda x: D(x["amount"]), reverse=True)
    return items


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------
def _month_of(d: date | None) -> str | None:
    return f"{d.year:04d}-{d.month:02d}" if d else None


def activity_month_range(db: Session, uid: int) -> tuple[str | None, str | None]:
    candidates: list[str] = []

    d = db.query(func.min(Income.received_date)).filter(Income.user_id == uid, Income.deleted_at.is_(None)).scalar()
    if d:
        candidates.append(_month_of(d))
    d = db.query(func.max(Income.received_date)).filter(Income.user_id == uid, Income.deleted_at.is_(None)).scalar()
    latest_candidates: list[str] = []
    if d:
        latest_candidates.append(_month_of(d))

    d = (
        db.query(func.min(Expense.expense_date))
        .filter(Expense.user_id == uid, Expense.deleted_at.is_(None))
        .scalar()
    )
    if d:
        candidates.append(_month_of(d))
    d = (
        db.query(func.max(Expense.expense_date))
        .filter(Expense.user_id == uid, Expense.deleted_at.is_(None))
        .scalar()
    )
    if d:
        latest_candidates.append(_month_of(d))

    bill_min = (
        db.query(func.min(Expense.billing_month))
        .filter(
            Expense.user_id == uid,
            Expense.deleted_at.is_(None),
            Expense.billing_month.isnot(None),
        )
        .scalar()
    )
    if bill_min:
        candidates.append(str(bill_min)[:7])
    bill_max = (
        db.query(func.max(Expense.billing_month))
        .filter(
            Expense.user_id == uid,
            Expense.deleted_at.is_(None),
            Expense.billing_month.isnot(None),
        )
        .scalar()
    )
    if bill_max:
        latest_candidates.append(str(bill_max)[:7])

    d = (
        db.query(func.min(ExpensePayment.payment_date))
        .join(Expense, and_(Expense.id == ExpensePayment.expense_id, Expense.user_id == ExpensePayment.user_id))
        .filter(ExpensePayment.user_id == uid, ExpensePayment.deleted_at.is_(None), Expense.deleted_at.is_(None))
        .scalar()
    )
    if d:
        candidates.append(_month_of(d))
    d = (
        db.query(func.max(ExpensePayment.payment_date))
        .join(Expense, and_(Expense.id == ExpensePayment.expense_id, Expense.user_id == ExpensePayment.user_id))
        .filter(ExpensePayment.user_id == uid, ExpensePayment.deleted_at.is_(None), Expense.deleted_at.is_(None))
        .scalar()
    )
    if d:
        latest_candidates.append(_month_of(d))

    d = (
        db.query(func.min(LoanTransaction.transaction_date))
        .join(Loan, and_(Loan.id == LoanTransaction.loan_id, Loan.user_id == LoanTransaction.user_id))
        .filter(LoanTransaction.user_id == uid, LoanTransaction.deleted_at.is_(None), Loan.deleted_at.is_(None))
        .scalar()
    )
    if d:
        candidates.append(_month_of(d))
    d = (
        db.query(func.max(LoanTransaction.transaction_date))
        .join(Loan, and_(Loan.id == LoanTransaction.loan_id, Loan.user_id == LoanTransaction.user_id))
        .filter(LoanTransaction.user_id == uid, LoanTransaction.deleted_at.is_(None), Loan.deleted_at.is_(None))
        .scalar()
    )
    if d:
        latest_candidates.append(_month_of(d))

    d = db.query(func.min(Loan.loan_date)).filter(Loan.user_id == uid, Loan.deleted_at.is_(None)).scalar()
    if d:
        candidates.append(_month_of(d))
    d = db.query(func.max(Loan.loan_date)).filter(Loan.user_id == uid, Loan.deleted_at.is_(None)).scalar()
    if d:
        latest_candidates.append(_month_of(d))

    earliest = min(candidates) if candidates else None
    latest = max(latest_candidates) if latest_candidates else None
    return earliest, latest


def list_history_months(db: Session, uid: int, us: dict, year: int | None = None) -> dict:
    today_month = current_month(us.get("timezone"))
    earliest, latest = activity_month_range(db, uid)
    if earliest is None:
        earliest = today_month
    if latest is None or latest < today_month:
        latest = today_month
    months: list[str] = []
    cursor = earliest
    guard = 0
    while cursor <= latest and guard < 1200:
        months.append(cursor)
        cursor = add_months(cursor, 1)
        guard += 1
    all_years = sorted({int(m[:4]) for m in months} | {int(today_month[:4])}, reverse=True)
    if year is not None:
        months = [m for m in months if int(m[:4]) == year]
    months.sort(reverse=True)
    items = [month_summary(db, uid, m, us) for m in months]
    return {"items": items, "total": len(items), "years": all_years, "year": year}


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
def build_dashboard(db: Session, uid: int, month: str, us: dict | None = None) -> dict:
    us = us if us is not None else get_user_settings(db, uid)
    summary = month_summary(db, uid, month, us)
    start, nxt = month_bounds(month)

    trend = []
    for m in last_months(month, 6):
        core = core_month_raw(db, uid, m)
        trend.append(
            {
                "month": m,
                "label": month_label(m),
                "short_label": month_label(m).split()[0][:3] + " " + m[2:4],
                "income": money(core["total_income"]),
                "expenses": money(core["total_expenses"]),
                "remaining_balance": money(core["remaining_balance"]),
                "net_cash_flow": money(core["net_cash_flow"]),
            }
        )

    return {
        "month": month,
        "month_label": month_label(month),
        "household_name": us.get("household_name") or "My Household",
        "summary": summary,
        "trend": trend,
        "income_split": [
            {"name": "Regular income", "value": summary["regular_income"]},
            {"name": "Extra income", "value": summary["extra_income"]},
            {"name": "Lent money", "value": summary["lent_money"]},
        ],
        "expense_mix": [
            {"name": "Daily / extra expenses", "value": summary["daily_expenses"]},
            {"name": "Fixed expenses", "value": summary["fixed_expenses_billed"]},
            {"name": "Borrowed money", "value": summary["borrowed_money"]},
        ],
        "category_breakdown": expense_category_breakdown(db, uid, start, nxt),
        "income_by_category": income_category_breakdown(db, uid, start, nxt),
    }


# ---------------------------------------------------------------------------
# Monthly and annual reports
# ---------------------------------------------------------------------------
def _bills_for_month(db: Session, uid: int, month: str) -> list[dict]:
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
    cat_names = dict(
        db.query(ExpenseCategory.id, ExpenseCategory.name).filter(ExpenseCategory.user_id == uid).all()
    )
    bill_ids = [b.id for b in bills]
    payments_by_bill: dict[int, list[ExpensePayment]] = {}
    if bill_ids:
        pays = (
            db.query(ExpensePayment)
            .filter(
                ExpensePayment.user_id == uid,
                ExpensePayment.expense_id.in_(bill_ids),
                ExpensePayment.deleted_at.is_(None),
            )
            .order_by(ExpensePayment.payment_date.asc(), ExpensePayment.id.asc())
            .all()
        )
        for p in pays:
            payments_by_bill.setdefault(p.expense_id, []).append(p)
    return [serialize_bill(b, cat_names.get(b.category_id), payments_by_bill.get(b.id, [])) for b in bills]


def _loans_for_report(db: Session, uid: int, loan_type: str) -> list[dict]:
    loans = (
        db.query(Loan)
        .filter(Loan.user_id == uid, Loan.deleted_at.is_(None), Loan.loan_type == loan_type)
        .order_by(Loan.loan_date.desc(), Loan.id.desc())
        .all()
    )
    loan_ids = [l.id for l in loans]
    tx_by_loan: dict[int, list[LoanTransaction]] = {}
    if loan_ids:
        txns = (
            db.query(LoanTransaction)
            .filter(
                LoanTransaction.user_id == uid,
                LoanTransaction.loan_id.in_(loan_ids),
                LoanTransaction.deleted_at.is_(None),
            )
            .all()
        )
        for t in txns:
            tx_by_loan.setdefault(t.loan_id, []).append(t)
    return [serialize_loan(l, tx_by_loan.get(l.id, [])) for l in loans]


def _month_loan_transactions(db: Session, uid: int, start: date, end: date) -> tuple[list[dict], list[dict]]:
    rows = (
        db.query(LoanTransaction, Loan)
        .join(Loan, and_(Loan.id == LoanTransaction.loan_id, Loan.user_id == LoanTransaction.user_id))
        .filter(
            LoanTransaction.user_id == uid,
            LoanTransaction.deleted_at.is_(None),
            LoanTransaction.transaction_date >= start,
            LoanTransaction.transaction_date < end,
            Loan.deleted_at.is_(None),
        )
        .order_by(LoanTransaction.transaction_date.asc(), LoanTransaction.id.asc())
        .all()
    )
    repayments: list[dict] = []
    receipts: list[dict] = []
    for tx, loan in rows:
        item = serialize_loan_transaction(tx)
        item["person_name"] = loan.person_name
        item["loan_type"] = loan.loan_type
        if tx.transaction_type == "repayment" and loan.loan_type == "borrowed":
            repayments.append(item)
        elif tx.transaction_type == "receipt" and loan.loan_type == "lent":
            receipts.append(item)
    return repayments, receipts


def build_monthly_report(db: Session, user: User, month: str, us: dict | None = None) -> dict:
    uid = user.id
    us = us if us is not None else get_user_settings(db, uid)
    start, nxt = month_bounds(month)
    summary = month_summary(db, uid, month, us)
    core = core_month_raw(db, uid, month)

    income_rows = (
        db.query(Income, IncomeCategory.name)
        .outerjoin(
            IncomeCategory,
            and_(IncomeCategory.id == Income.category_id, IncomeCategory.user_id == Income.user_id),
        )
        .filter(
            Income.user_id == uid,
            Income.deleted_at.is_(None),
            Income.received_date >= start,
            Income.received_date < nxt,
        )
        .order_by(Income.received_date.asc(), Income.id.asc())
        .all()
    )
    income_items = [serialize_income(row, cat_name) for row, cat_name in income_rows]

    daily_rows = (
        db.query(Expense, ExpenseCategory.name)
        .outerjoin(
            ExpenseCategory,
            and_(ExpenseCategory.id == Expense.category_id, ExpenseCategory.user_id == Expense.user_id),
        )
        .filter(
            Expense.user_id == uid,
            Expense.expense_type == "daily",
            Expense.deleted_at.is_(None),
            Expense.expense_date >= start,
            Expense.expense_date < nxt,
        )
        .order_by(Expense.expense_date.asc(), Expense.id.asc())
        .all()
    )
    daily_items = [serialize_daily(exp, cat_name) for exp, cat_name in daily_rows]

    fixed_items = _bills_for_month(db, uid, month)
    fixed_billed = sum((D(b["amount"]) for b in fixed_items), ZERO)
    fixed_paid_against = sum((min(D(b["paid_amount"]), D(b["amount"])) for b in fixed_items), ZERO)
    fixed_unpaid = sum((D(b["remaining_amount"]) for b in fixed_items), ZERO)

    borrowed_items = _loans_for_report(db, uid, "borrowed")
    lent_items = _loans_for_report(db, uid, "lent")
    repayments, receipts = _month_loan_transactions(db, uid, start, nxt)

    borrowed_totals = {
        "original": money(sum((D(x["original_amount"]) for x in borrowed_items), ZERO)),
        "repaid": money(sum((D(x["settled_amount"]) for x in borrowed_items), ZERO)),
        "outstanding": money(sum((D(x["outstanding_amount"]) for x in borrowed_items), ZERO)),
        "borrowed_this_month": money(core["borrowed_money"]),
        "repaid_this_month": money(core["borrowing_repayments_made"]),
    }
    lent_totals = {
        "original": money(sum((D(x["original_amount"]) for x in lent_items), ZERO)),
        "received": money(sum((D(x["settled_amount"]) for x in lent_items), ZERO)),
        "outstanding": money(sum((D(x["outstanding_amount"]) for x in lent_items), ZERO)),
        "lent_this_month": money(core["lent_money"]),
        "received_this_month": money(core["lending_receipts_received"]),
    }

    prev_month = add_months(month, -1)
    prev_core = core_month_raw(db, uid, prev_month)

    return {
        "period": {
            "scope": "monthly",
            "month": month,
            "label": month_label(month),
            "generated_at": iso(_utcnow()),
            "user": {"id": user.id, "full_name": user.full_name, "email": user.email},
        },
        "summary": summary,
        "cash_flow": {
            "opening_balance_configured": summary["opening_balance_configured"],
            "opening_balance": summary["opening_balance"],
            "month_opening_balance": summary["month_opening_balance"],
            "income": summary["total_income"],
            "regular_income": summary["regular_income"],
            "extra_income": summary["extra_income"],
            "lent_money": summary["lent_money"],
            "borrowed_money": summary["borrowed_money"],
            "fixed_expenses": summary["fixed_expenses_billed"],
            "fixed_expenses_paid": summary["fixed_expenses_paid"],
            "daily_expenses": summary["daily_expenses"],
            "total_expenses": summary["total_expenses"],
            "remaining_balance": summary["remaining_balance"],
            "lending_receipts_received": summary["lending_receipts_received"],
            "borrowing_repayments_made": summary["borrowing_repayments_made"],
            "net_cash_flow": summary["net_cash_flow"],
            "available_balance": summary["available_balance"],
            "closing_cash_balance": summary["closing_cash_balance"],
        },
        "remaining_balance": summary["remaining_balance"],
        "income": {
            "items": income_items,
            "totals": {
                "regular": summary["regular_income"],
                "extra": summary["extra_income"],
                "lent": summary["lent_money"],
                "total": summary["total_income"],
            },
        },
        "fixed_expenses": {
            "items": fixed_items,
            "totals": {
                "billed": money(fixed_billed),
                "paid_against_bills": money(fixed_paid_against),
                "unpaid": money(fixed_unpaid),
                "paid_this_month": summary["fixed_expenses_paid"],
            },
        },
        "daily_expenses": {
            "items": daily_items,
            "totals": {"total": summary["daily_expenses"]},
        },
        "borrowing": {"items": borrowed_items, "totals": borrowed_totals},
        "lending": {"items": lent_items, "totals": lent_totals},
        "repayments": {"items": repayments, "total": summary["borrowing_repayments_made"]},
        "receipts": {"items": receipts, "total": summary["lending_receipts_received"]},
        "category_breakdown": {
            "expenses": expense_category_breakdown(db, uid, start, nxt),
            "income": income_category_breakdown(db, uid, start, nxt),
        },
        "previous_month": {
            "month": prev_month,
            "label": month_label(prev_month),
            "total_income": money(prev_core["total_income"]),
            "total_expenses": money(prev_core["total_expenses"]),
            "remaining_balance": money(prev_core["remaining_balance"]),
            "net_cash_flow": money(prev_core["net_cash_flow"]),
        },
    }


def build_annual_report(db: Session, user: User, year: int, tz_name: str | None = None) -> dict:
    uid = user.id
    us = get_user_settings(db, uid)
    months = [f"{year:04d}-{m:02d}" for m in range(1, 13)]
    month_rows: list[dict] = []
    sum_keys = (
        "regular_income",
        "extra_income",
        "lent_money",
        "total_income",
        "fixed_expenses_paid",
        "fixed_expenses_billed",
        "unpaid_fixed_bills",
        "daily_expenses",
        "borrowed_money",
        "total_expenses",
        "remaining_balance",
        "borrowing_repayments_made",
        "lending_receipts_received",
        "net_cash_flow",
    )
    totals: dict[str, Decimal] = {k: ZERO for k in sum_keys}
    for m in months:
        core = core_month_raw(db, uid, m)
        for k in sum_keys:
            totals[k] += core[k]
        month_rows.append({"month": m, "label": month_label(m), **_serialize_core(core)})

    latest_month = min(f"{year:04d}-12", current_month(tz_name or us.get("timezone"))) if year >= int(current_month(tz_name or us.get("timezone"))[:4]) else f"{year:04d}-12"
    latest_summary = month_summary(db, uid, latest_month, us)
    start = date(year, 1, 1)
    end = date(year + 1, 1, 1)

    summary = _serialize_core(totals)
    summary.update(
        {
            "year": year,
            "month": latest_month,
            "month_label": str(year),
            "opening_balance_configured": latest_summary["opening_balance_configured"],
            "opening_balance": latest_summary["opening_balance"],
            "month_opening_balance": latest_summary["month_opening_balance"],
            "available_balance": latest_summary["available_balance"],
            "closing_cash_balance": latest_summary["closing_cash_balance"],
            "cumulative_net_cash_flow": latest_summary["cumulative_net_cash_flow"],
            "borrowed_total_outstanding": latest_summary["borrowed_total_outstanding"],
            "lent_total_outstanding": latest_summary["lent_total_outstanding"],
        }
    )

    return {
        "period": {
            "scope": "annual",
            "year": year,
            "label": f"Year {year}",
            "generated_at": iso(_utcnow()),
            "user": {"id": user.id, "full_name": user.full_name, "email": user.email},
        },
        "summary": summary,
        "months": month_rows,
        "category_breakdown": {
            "expenses": expense_category_breakdown(db, uid, start, end),
            "income": income_category_breakdown(db, uid, start, end),
        },
    }
