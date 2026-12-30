"""Fixed / extra expenses, partial payments, recurring bills and templates.

Fixed bills keep ``paid_amount`` equal to the sum of their active payment
records. Extra (daily) expenses are paid in full when recorded.
"""
from __future__ import annotations

import sqlite3
from decimal import Decimal

from app.database import Database
from app.errors import ConflictError, NotFoundError, ValidationError
from app.models.category import RecurringTemplate
from app.models.expense import Expense, ExpensePayment
from app.repositories.category_repository import CategoryRepository
from app.repositories.expense_repository import ExpenseRepository
from app.repositories.ledger_repository import LedgerRepository
from app.services.audit_service import AuditService
from app.services.permission_service import PermissionService
from app.utils.date_helpers import month_due_date, month_of, now_iso, Period
from app.utils.formatters import format_number, money_dec
from app.utils.validators import (
    validate_amount,
    validate_choice,
    validate_date,
    validate_month,
    validate_optional_text,
    validate_required_text,
)

EXPENSE_TYPES = ("fixed", "extra")
ZERO = Decimal("0.00")


def derive_status(paid: Decimal, amount: Decimal) -> str:
    """Derive the payment status from paid and billed amounts."""
    if paid <= ZERO:
        return "unpaid"
    if paid < amount:
        return "partially_paid"
    return "paid"


def _expense_snapshot(expense: Expense) -> dict:
    return {
        "id": expense.id,
        "title": expense.title,
        "category": expense.category_name,
        "expense_type": expense.expense_type,
        "amount": expense.amount,
        "expected_amount": expense.expected_amount,
        "paid_amount": expense.paid_amount,
        "status": expense.status,
        "expense_date": expense.expense_date,
        "due_date": expense.due_date,
        "paid_date": expense.paid_date,
        "description": expense.description,
    }


def _template_snapshot(template: RecurringTemplate) -> dict:
    return {
        "id": template.id,
        "title": template.title,
        "category_id": template.category_id,
        "category": template.category_name,
        "expected_amount": template.expected_amount,
        "due_day": template.due_day,
        "notes": template.notes,
        "is_active": template.is_active,
    }


class ExpenseService:
    def __init__(
        self,
        db: Database,
        repo: ExpenseRepository,
        categories: CategoryRepository,
        ledger: LedgerRepository,
        audit: AuditService,
        permissions: PermissionService,
    ):
        self.db = db
        self.repo = repo
        self.categories = categories
        self.ledger = ledger
        self.audit = audit
        self.permissions = permissions

    # ------------------------------------------------------------------ helpers
    def _clean_common(self, data: dict, existing: Expense | None, expense_type: str) -> dict:
        title = validate_required_text(data.get("title"), "Title", 1, 120)
        amount = validate_amount(data.get("amount"), "Amount")
        expense_date = validate_date(data.get("expense_date"), "Expense date")
        description = validate_optional_text(data.get("description"), "Description", 500)
        payment_method = validate_optional_text(data.get("payment_method"), "Payment method", 40)
        try:
            category_id = int(data.get("category_id"))
        except (TypeError, ValueError) as exc:
            raise ValidationError("Choose a valid expense category.") from exc
        category = self.categories.get_expense(category_id)
        if category is None or category.expense_type != expense_type:
            label = "fixed" if expense_type == "fixed" else "daily / extra"
            raise ValidationError(f"Choose a valid {label} expense category.")
        category_changed = existing is None or existing.category_id != category.id
        if category_changed and not category.is_active:
            raise ValidationError(
                f"Category '{category.name}' is inactive. Choose an active category."
            )
        return {
            "title": title,
            "category_id": category.id,
            "category_name": category.name,
            "amount": amount,
            "expense_date": expense_date,
            "billing_month": month_of(expense_date),
            "description": description,
            "payment_method": payment_method,
        }

    def _optional_expected(self, data: dict, existing: Expense | None) -> float | None:
        raw = data.get("expected_amount")
        if raw is None or str(raw).strip() == "":
            return existing.expected_amount if existing is not None else None
        return float(validate_amount(raw, "Expected amount"))

    # ------------------------------------------------------------------ commands
    def create_expense(self, actor, data: dict) -> int:
        self.permissions.require(actor, "expenses.create")
        expense_type = validate_choice(data.get("expense_type"), EXPENSE_TYPES, "Expense type")
        common = self._clean_common(data, existing=None, expense_type=expense_type)
        amount: Decimal = common["amount"]
        ts = now_iso()

        if expense_type == "extra":
            row = {
                **common,
                "amount": float(amount),
                "expense_type": "extra",
                "recurring_template_id": None,
                "expected_amount": None,
                "due_date": None,
                "paid_amount": float(amount),
                "paid_date": common["expense_date"],
                "status": "paid",
                "created_by": actor.id,
                "created_at": ts,
                "updated_at": ts,
            }
            row.pop("category_name")
            with self.db.transaction():
                expense_id = self.repo.create(row)
                created = self.repo.get(expense_id)
                self.audit.log(
                    "expense.created",
                    actor_id=actor.id,
                    entity_type="expense",
                    entity_id=expense_id,
                    new=_expense_snapshot(created),
                )
            return expense_id

        expected_amount = self._optional_expected(data, existing=None)
        due_date = validate_date(data.get("due_date"), "Due date", allow_empty=True)
        raw_paid = data.get("paid_amount", 0)
        paid = validate_amount(
            raw_paid if str(raw_paid).strip() != "" else 0, "Paid amount", allow_zero=True
        )
        if paid > amount:
            raise ValidationError("Paid amount cannot exceed the bill amount.")
        paid_date = validate_date(data.get("paid_date"), "Payment date", allow_empty=True)
        if paid > ZERO and not paid_date:
            paid_date = common["expense_date"]
        status = derive_status(paid, amount)
        row = {
            **common,
            "amount": float(amount),
            "expense_type": "fixed",
            "recurring_template_id": None,
            "expected_amount": expected_amount,
            "due_date": due_date,
            "paid_amount": float(paid),
            "paid_date": paid_date if paid > ZERO else None,
            "status": status,
            "created_by": actor.id,
            "created_at": ts,
            "updated_at": ts,
        }
        row.pop("category_name")
        with self.db.transaction():
            expense_id = self.repo.create(row)
            if paid > ZERO:
                self.repo.insert_payment(
                    {
                        "expense_id": expense_id,
                        "amount": float(paid),
                        "payment_date": paid_date,
                        "payment_method": common["payment_method"],
                        "notes": "Initial payment",
                        "created_by": actor.id,
                        "created_at": ts,
                    }
                )
            created = self.repo.get(expense_id)
            self.audit.log(
                "expense.created",
                actor_id=actor.id,
                entity_type="expense",
                entity_id=expense_id,
                new=_expense_snapshot(created),
            )
        return expense_id

    def update_expense(self, actor, expense_id: int, data: dict) -> None:
        self.permissions.require(actor, "expenses.update")
        existing = self.repo.get(expense_id)
        if existing is None:
            raise NotFoundError("Expense not found.")
        submitted_type = data.get("expense_type")
        if submitted_type and submitted_type != existing.expense_type:
            raise ValidationError(
                "Expense type cannot be changed after creation. Delete the record and add a new one instead."
            )
        expense_type = existing.expense_type
        common = self._clean_common(data, existing, expense_type)
        amount: Decimal = common["amount"]
        before = _expense_snapshot(existing)
        ts = now_iso()

        fields = {
            "title": common["title"],
            "category_id": common["category_id"],
            "amount": float(amount),
            "expense_date": common["expense_date"],
            "billing_month": common["billing_month"],
            "description": common["description"],
            "payment_method": common["payment_method"],
            "updated_at": ts,
        }
        if expense_type == "extra":
            fields["paid_amount"] = float(amount)
            fields["paid_date"] = common["expense_date"]
            fields["status"] = "paid"
        else:
            paid = money_dec(existing.paid_amount)
            if paid > amount:
                raise ValidationError(
                    f"Amount cannot be less than the amount already paid (Rs. {format_number(paid)}). "
                    "Delete a payment first if the bill was reduced."
                )
            fields["expected_amount"] = self._optional_expected(data, existing)
            fields["due_date"] = validate_date(data.get("due_date"), "Due date", allow_empty=True)

        with self.db.transaction():
            self.repo.update(expense_id, **fields)
            updated = self.repo.get(expense_id)
            self.audit.log(
                "expense.updated",
                actor_id=actor.id,
                entity_type="expense",
                entity_id=expense_id,
                old=before,
                new=_expense_snapshot(updated),
            )

    def record_payment(
        self,
        actor,
        expense_id: int,
        amount,
        payment_date,
        payment_method: str = "",
        notes: str = "",
    ) -> int:
        self.permissions.require(actor, "expenses.update")
        existing = self.repo.get(expense_id)
        if existing is None:
            raise NotFoundError("Expense not found.")
        if existing.expense_type != "fixed":
            raise ValidationError(
                "Payments can only be recorded against fixed expenses. Daily / extra expenses are paid when recorded."
            )
        amt = validate_amount(amount, "Payment amount")
        total = money_dec(existing.amount)
        paid = money_dec(existing.paid_amount)
        remaining = total - paid
        if remaining <= ZERO:
            raise ValidationError("This expense is already fully paid.")
        if amt > remaining:
            raise ValidationError(
                f"Payment exceeds the remaining balance of Rs. {format_number(remaining)}."
            )
        pdate = validate_date(payment_date, "Payment date")
        method = validate_optional_text(payment_method, "Payment method", 40)
        clean_notes = validate_optional_text(notes, "Notes", 300)
        new_paid = paid + amt
        status = derive_status(new_paid, total)
        latest_paid_date = max(d for d in (existing.paid_date, pdate) if d)
        ts = now_iso()
        with self.db.transaction():
            payment_id = self.repo.insert_payment(
                {
                    "expense_id": expense_id,
                    "amount": float(amt),
                    "payment_date": pdate,
                    "payment_method": method,
                    "notes": clean_notes,
                    "created_by": actor.id,
                    "created_at": ts,
                }
            )
            self.repo.update(
                expense_id,
                paid_amount=float(new_paid),
                status=status,
                paid_date=latest_paid_date,
                updated_at=ts,
            )
            self.audit.log(
                "expense.payment_recorded",
                actor_id=actor.id,
                entity_type="expense",
                entity_id=expense_id,
                old={"paid_amount": existing.paid_amount, "status": existing.status},
                new={
                    "payment_id": payment_id,
                    "payment_amount": float(amt),
                    "payment_date": pdate,
                    "paid_amount": float(new_paid),
                    "status": status,
                },
            )
        return payment_id

    def delete_payment(self, actor, payment_id: int) -> None:
        self.permissions.require(actor, "expenses.update")
        payment = self.repo.get_payment(payment_id)
        if payment is None:
            raise NotFoundError("Payment not found.")
        expense = self.repo.get(payment.expense_id)
        if expense is None:
            raise NotFoundError("Expense not found.")
        remaining_payments = [p for p in self.repo.list_payments(expense.id) if p.id != payment.id]
        new_paid = sum((money_dec(p.amount) for p in remaining_payments), ZERO)
        new_paid_date = max((p.payment_date for p in remaining_payments), default=None)
        status = derive_status(new_paid, money_dec(expense.amount))
        ts = now_iso()
        with self.db.transaction():
            self.repo.soft_delete_payment(payment_id, actor.id, ts)
            self.repo.update(
                expense.id,
                paid_amount=float(new_paid),
                paid_date=new_paid_date,
                status=status,
                updated_at=ts,
            )
            self.audit.log(
                "expense.payment_deleted",
                actor_id=actor.id,
                entity_type="expense",
                entity_id=expense.id,
                old={
                    "payment_id": payment.id,
                    "payment_amount": payment.amount,
                    "payment_date": payment.payment_date,
                    "paid_amount": expense.paid_amount,
                },
                new={"paid_amount": float(new_paid), "status": status},
            )

    def delete_expense(self, actor, expense_id: int) -> None:
        self.permissions.require(actor, "expenses.delete")
        existing = self.repo.get(expense_id)
        if existing is None:
            raise NotFoundError("Expense not found.")
        ts = now_iso()
        payments = self.repo.list_payments(expense_id)
        with self.db.transaction():
            self.repo.soft_delete(expense_id, actor.id, ts)
            self.audit.log(
                "expense.deleted",
                actor_id=actor.id,
                entity_type="expense",
                entity_id=expense_id,
                old={**_expense_snapshot(existing), "payments_deleted": len(payments)},
                new={"deleted": True},
            )

    # -------------------------------------------------------------- recurring bills
    def generate_recurring_for_month(self, actor, month_key: str) -> int:
        """Create unpaid fixed bills from active templates for a month (no duplicates)."""
        self.permissions.require(actor, "expenses.create")
        month = validate_month(month_key)
        created = 0
        ts = now_iso()
        with self.db.transaction():
            for template in self.categories.list_templates(active_only=True):
                if self.repo.exists_for_template_month(template.id, month):
                    continue
                category = self.categories.get_expense(template.category_id)
                if category is None or not category.is_active or category.expense_type != "fixed":
                    continue
                due = month_due_date(month, template.due_day)
                row = {
                    "category_id": template.category_id,
                    "recurring_template_id": template.id,
                    "title": template.title,
                    "amount": float(template.expected_amount),
                    "expected_amount": float(template.expected_amount),
                    "paid_amount": 0.0,
                    "expense_type": "fixed",
                    "status": "unpaid",
                    "expense_date": due,
                    "billing_month": month,
                    "due_date": due,
                    "paid_date": None,
                    "payment_method": "",
                    "description": template.notes,
                    "created_by": actor.id,
                    "created_at": ts,
                    "updated_at": ts,
                }
                try:
                    expense_id = self.repo.create(row)
                except sqlite3.IntegrityError as exc:  # unique index backstop
                    if "UNIQUE" in str(exc).upper():
                        continue
                    raise
                created += 1
                self.audit.log(
                    "expense.generated_from_template",
                    actor_id=actor.id,
                    entity_type="expense",
                    entity_id=expense_id,
                    new={
                        "id": expense_id,
                        "template_id": template.id,
                        "title": template.title,
                        "billing_month": month,
                        "due_date": due,
                        "amount": float(template.expected_amount),
                    },
                )
        return created

    # -------------------------------------------------------------- templates
    def _clean_template(self, data: dict, existing: RecurringTemplate | None) -> dict:
        title = validate_required_text(data.get("title"), "Title", 1, 120)
        expected_amount = validate_amount(data.get("expected_amount"), "Expected amount")
        try:
            due_day = int(data.get("due_day"))
        except (TypeError, ValueError) as exc:
            raise ValidationError("Due day must be a whole number between 1 and 31.") from exc
        if not 1 <= due_day <= 31:
            raise ValidationError("Due day must be between 1 and 31.")
        notes = validate_optional_text(data.get("notes"), "Notes", 300)
        try:
            category_id = int(data.get("category_id"))
        except (TypeError, ValueError) as exc:
            raise ValidationError("Choose a valid fixed expense category.") from exc
        category = self.categories.get_expense(category_id)
        if category is None or category.expense_type != "fixed":
            raise ValidationError("Recurring bills need a fixed expense category.")
        category_changed = existing is None or existing.category_id != category.id
        if category_changed and not category.is_active:
            raise ValidationError(f"Category '{category.name}' is inactive. Choose an active category.")
        return {
            "title": title,
            "category_id": category.id,
            "expected_amount": float(expected_amount),
            "due_day": due_day,
            "notes": notes,
        }

    def list_templates(self, actor, active_only: bool = False) -> list[RecurringTemplate]:
        self.permissions.require(actor, "expenses.view")
        return self.categories.list_templates(active_only=active_only)

    def create_template(self, actor, data: dict) -> int:
        self.permissions.require(actor, "expenses.create")
        clean = self._clean_template(data, existing=None)
        ts = now_iso()
        with self.db.transaction():
            template_id = self.categories.create_template(
                category_id=clean["category_id"],
                title=clean["title"],
                expected_amount=clean["expected_amount"],
                due_day=clean["due_day"],
                notes=clean["notes"],
                at=ts,
            )
            template = self.categories.get_template(template_id)
            self.audit.log(
                "expense_template.created",
                actor_id=actor.id,
                entity_type="expense_template",
                entity_id=template_id,
                new=_template_snapshot(template),
            )
        return template_id

    def update_template(self, actor, template_id: int, data: dict) -> None:
        self.permissions.require(actor, "expenses.update")
        existing = self.categories.get_template(template_id)
        if existing is None:
            raise NotFoundError("Recurring template not found.")
        clean = self._clean_template(data, existing)
        is_active = bool(data.get("is_active", existing.is_active))
        ts = now_iso()
        with self.db.transaction():
            self.categories.update_template(
                template_id,
                category_id=clean["category_id"],
                title=clean["title"],
                expected_amount=clean["expected_amount"],
                due_day=clean["due_day"],
                notes=clean["notes"],
                is_active=is_active,
                at=ts,
            )
            template = self.categories.get_template(template_id)
            self.audit.log(
                "expense_template.updated",
                actor_id=actor.id,
                entity_type="expense_template",
                entity_id=template_id,
                old=_template_snapshot(existing),
                new=_template_snapshot(template),
            )

    def set_template_active(self, actor, template_id: int, active: bool) -> None:
        self.permissions.require(actor, "expenses.update")
        existing = self.categories.get_template(template_id)
        if existing is None:
            raise NotFoundError("Recurring template not found.")
        active = bool(active)
        if existing.is_active == active:
            return
        ts = now_iso()
        with self.db.transaction():
            self.categories.set_template_active(template_id, active, ts)
            self.audit.log(
                "expense_template.activated" if active else "expense_template.deactivated",
                actor_id=actor.id,
                entity_type="expense_template",
                entity_id=template_id,
                old={"is_active": existing.is_active},
                new={"is_active": active},
            )

    def delete_template(self, actor, template_id: int) -> None:
        self.permissions.require(actor, "expenses.update")
        existing = self.categories.get_template(template_id)
        if existing is None:
            raise NotFoundError("Recurring template not found.")
        if existing.times_generated > 0:
            raise ConflictError(
                "This template has already generated bills and must be kept for history. "
                "Deactivate it instead."
            )
        with self.db.transaction():
            self.categories.delete_template(template_id)
            self.audit.log(
                "expense_template.deleted",
                actor_id=actor.id,
                entity_type="expense_template",
                entity_id=template_id,
                old=_template_snapshot(existing),
            )

    # ------------------------------------------------------------------ queries
    def list_expenses(
        self,
        actor,
        period: Period,
        expense_type: str | None = None,
        status: str | None = None,
        search: str | None = None,
    ) -> list[Expense]:
        self.permissions.require(actor, "expenses.view")
        return self.repo.list_for_period(period.start, period.end, expense_type, status, search)

    def get_expense(self, actor, expense_id: int) -> Expense:
        self.permissions.require(actor, "expenses.view")
        expense = self.repo.get(expense_id)
        if expense is None:
            raise NotFoundError("Expense not found.")
        return expense

    def list_payments(self, actor, expense_id: int) -> list[ExpensePayment]:
        self.permissions.require(actor, "expenses.view")
        return self.repo.list_payments(expense_id)

    def totals(self, actor, period: Period) -> dict:
        self.permissions.require(actor, "expenses.view")
        return self.ledger.expense_summary(period.start, period.end)
