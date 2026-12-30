"""Monthly income service."""
from __future__ import annotations

from app.database import Database
from app.errors import NotFoundError, ValidationError
from app.models.income import IncomeRecord
from app.repositories.category_repository import CategoryRepository
from app.repositories.income_repository import IncomeRepository
from app.repositories.ledger_repository import LedgerRepository
from app.services.audit_service import AuditService
from app.services.permission_service import PermissionService
from app.utils.date_helpers import now_iso, Period
from app.utils.validators import (
    validate_amount,
    validate_choice,
    validate_date,
    validate_optional_text,
    validate_required_text,
)

INCOME_TYPES = ("regular", "extra")


def _snapshot(record: IncomeRecord) -> dict:
    return {
        "id": record.id,
        "title": record.title,
        "category": record.category_name,
        "amount": record.amount,
        "income_type": record.income_type,
        "received_date": record.received_date,
        "description": record.description,
    }


class IncomeService:
    def __init__(
        self,
        db: Database,
        repo: IncomeRepository,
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

    # -- validation ------------------------------------------------------------
    def _validate(self, data: dict, existing: IncomeRecord | None = None) -> dict:
        title = validate_required_text(data.get("title"), "Title / source", 1, 120)
        amount = validate_amount(data.get("amount"), "Amount")
        income_type = validate_choice(data.get("income_type"), INCOME_TYPES, "Income type")
        received_date = validate_date(data.get("received_date"), "Date received")
        description = validate_optional_text(data.get("description"), "Description", 500)
        try:
            category_id = int(data.get("category_id"))
        except (TypeError, ValueError) as exc:
            raise ValidationError("Choose a valid income category.") from exc
        category = self.categories.get_income(category_id)
        if category is None:
            raise ValidationError("Choose a valid income category.")
        category_changed = existing is None or existing.category_id != category.id
        if category_changed and not category.is_active:
            raise ValidationError(
                f"Category '{category.name}' is inactive. Choose an active category."
            )
        return {
            "title": title,
            "category_id": category.id,
            "amount": float(amount),
            "income_type": income_type,
            "received_date": received_date,
            "description": description,
        }

    # -- commands --------------------------------------------------------------
    def create_income(self, actor, data: dict) -> int:
        self.permissions.require(actor, "income.create")
        clean = self._validate(data)
        ts = now_iso()
        with self.db.transaction():
            income_id = self.repo.create(
                {**clean, "created_by": actor.id, "created_at": ts, "updated_at": ts}
            )
            self.audit.log(
                "income.created",
                actor_id=actor.id,
                entity_type="income",
                entity_id=income_id,
                new={"id": income_id, **clean},
            )
        return income_id

    def update_income(self, actor, income_id: int, data: dict) -> None:
        self.permissions.require(actor, "income.update")
        existing = self.repo.get(income_id)
        if existing is None:
            raise NotFoundError("Income record not found.")
        clean = self._validate(data, existing)
        before = _snapshot(existing)
        after = {
            "id": income_id,
            "title": clean["title"],
            "category": self.categories.get_income(clean["category_id"]).name,
            "amount": clean["amount"],
            "income_type": clean["income_type"],
            "received_date": clean["received_date"],
            "description": clean["description"],
        }
        with self.db.transaction():
            self.repo.update(income_id, **clean, updated_at=now_iso())
            self.audit.log(
                "income.updated",
                actor_id=actor.id,
                entity_type="income",
                entity_id=income_id,
                old=before,
                new=after,
            )

    def delete_income(self, actor, income_id: int) -> None:
        self.permissions.require(actor, "income.delete")
        existing = self.repo.get(income_id)
        if existing is None:
            raise NotFoundError("Income record not found.")
        ts = now_iso()
        with self.db.transaction():
            self.repo.soft_delete(income_id, actor.id, ts)
            self.audit.log(
                "income.deleted",
                actor_id=actor.id,
                entity_type="income",
                entity_id=income_id,
                old=_snapshot(existing),
                new={"deleted": True},
            )

    # -- queries ---------------------------------------------------------------
    def list_income(self, actor, period: Period, search: str | None = None) -> list[IncomeRecord]:
        self.permissions.require(actor, "income.view")
        return self.repo.list_for_period(period.start, period.end, search)

    def get_income(self, actor, income_id: int) -> IncomeRecord:
        self.permissions.require(actor, "income.view")
        record = self.repo.get(income_id)
        if record is None:
            raise NotFoundError("Income record not found.")
        return record

    def totals(self, actor, period: Period) -> dict:
        self.permissions.require(actor, "income.view")
        return self.ledger.income_summary(period.start, period.end)
