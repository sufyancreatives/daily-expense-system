"""Category management (create, rename, activate / deactivate, safe delete)."""
from __future__ import annotations

from app.database import Database
from app.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from app.models.category import ExpenseCategory, IncomeCategory
from app.repositories.category_repository import CategoryRepository
from app.services.audit_service import AuditService
from app.services.permission_service import PermissionService
from app.utils.date_helpers import now_iso
from app.utils.validators import validate_choice, validate_required_text

READ_PERMISSIONS = ("categories.manage", "income.view", "expenses.view")


class CategoryService:
    def __init__(
        self,
        db: Database,
        repo: CategoryRepository,
        audit: AuditService,
        permissions: PermissionService,
    ):
        self.db = db
        self.repo = repo
        self.audit = audit
        self.permissions = permissions

    def _require_reader(self, actor) -> None:
        if actor is None:
            self.permissions.require(actor, "categories.manage")
        if not any(key in actor.permissions for key in READ_PERMISSIONS):
            raise PermissionDeniedError("You are not allowed to view categories.")

    @staticmethod
    def _clean_name(name) -> str:
        return validate_required_text(name, "Category name", 2, 40)

    # -- queries ---------------------------------------------------------------
    def list_income_categories(self, actor, active_only: bool = False) -> list[IncomeCategory]:
        self._require_reader(actor)
        return self.repo.list_income(active_only=active_only)

    def list_expense_categories(
        self, actor, active_only: bool = False, expense_type: str | None = None
    ) -> list[ExpenseCategory]:
        self._require_reader(actor)
        if expense_type is not None:
            expense_type = validate_choice(expense_type, ("fixed", "extra"), "Category type")
        return self.repo.list_expense(active_only=active_only, expense_type=expense_type)

    # -- income categories -----------------------------------------------------
    def create_income_category(self, actor, name) -> int:
        self.permissions.require(actor, "categories.manage")
        clean = self._clean_name(name)
        if self.repo.find_income_by_name(clean) is not None:
            raise ConflictError(f"An income category named '{clean}' already exists.")
        ts = now_iso()
        with self.db.transaction():
            category_id = self.repo.create_income(clean, ts)
            self.audit.log(
                "category.income_created",
                actor_id=actor.id,
                entity_type="income_category",
                entity_id=category_id,
                new={"name": clean, "is_active": True},
            )
        return category_id

    def update_income_category(self, actor, category_id: int, name, is_active: bool) -> None:
        self.permissions.require(actor, "categories.manage")
        existing = self.repo.get_income(category_id)
        if existing is None:
            raise NotFoundError("Income category not found.")
        clean = self._clean_name(name)
        duplicate = self.repo.find_income_by_name(clean)
        if duplicate is not None and duplicate.id != existing.id:
            raise ConflictError(f"An income category named '{clean}' already exists.")
        active = bool(is_active)
        if existing.name == clean and existing.is_active == active:
            return
        ts = now_iso()
        with self.db.transaction():
            self.repo.update_income(category_id, clean, active, ts)
            self.audit.log(
                "category.income_updated",
                actor_id=actor.id,
                entity_type="income_category",
                entity_id=category_id,
                old={"name": existing.name, "is_active": existing.is_active},
                new={"name": clean, "is_active": active},
            )

    def delete_income_category(self, actor, category_id: int) -> None:
        self.permissions.require(actor, "categories.manage")
        existing = self.repo.get_income(category_id)
        if existing is None:
            raise NotFoundError("Income category not found.")
        if self.repo.income_in_use(category_id) > 0:
            raise ConflictError(
                f"'{existing.name}' is used by existing income records and cannot be deleted. "
                "Deactivate it instead."
            )
        with self.db.transaction():
            self.repo.delete_income(category_id)
            self.audit.log(
                "category.income_deleted",
                actor_id=actor.id,
                entity_type="income_category",
                entity_id=category_id,
                old={"name": existing.name, "is_active": existing.is_active},
            )

    # -- expense categories ----------------------------------------------------
    def create_expense_category(self, actor, name, expense_type: str) -> int:
        self.permissions.require(actor, "categories.manage")
        clean = self._clean_name(name)
        etype = validate_choice(expense_type, ("fixed", "extra"), "Category type")
        if self.repo.find_expense_by_name(clean, etype) is not None:
            raise ConflictError(
                f"A {etype} expense category named '{clean}' already exists."
            )
        ts = now_iso()
        with self.db.transaction():
            category_id = self.repo.create_expense(clean, etype, ts)
            self.audit.log(
                "category.expense_created",
                actor_id=actor.id,
                entity_type="expense_category",
                entity_id=category_id,
                new={"name": clean, "expense_type": etype, "is_active": True},
            )
        return category_id

    def update_expense_category(self, actor, category_id: int, name, is_active: bool) -> None:
        self.permissions.require(actor, "categories.manage")
        existing = self.repo.get_expense(category_id)
        if existing is None:
            raise NotFoundError("Expense category not found.")
        clean = self._clean_name(name)
        duplicate = self.repo.find_expense_by_name(clean, existing.expense_type)
        if duplicate is not None and duplicate.id != existing.id:
            raise ConflictError(
                f"A {existing.expense_type} expense category named '{clean}' already exists."
            )
        active = bool(is_active)
        if existing.name == clean and existing.is_active == active:
            return
        ts = now_iso()
        with self.db.transaction():
            self.repo.update_expense(category_id, clean, active, ts)
            self.audit.log(
                "category.expense_updated",
                actor_id=actor.id,
                entity_type="expense_category",
                entity_id=category_id,
                old={"name": existing.name, "expense_type": existing.expense_type, "is_active": existing.is_active},
                new={"name": clean, "expense_type": existing.expense_type, "is_active": active},
            )

    def delete_expense_category(self, actor, category_id: int) -> None:
        self.permissions.require(actor, "categories.manage")
        existing = self.repo.get_expense(category_id)
        if existing is None:
            raise NotFoundError("Expense category not found.")
        if self.repo.expense_in_use(category_id) > 0:
            raise ConflictError(
                f"'{existing.name}' is used by existing expenses or recurring templates and cannot be deleted. "
                "Deactivate it instead."
            )
        with self.db.transaction():
            self.repo.delete_expense(category_id)
            self.audit.log(
                "category.expense_deleted",
                actor_id=actor.id,
                entity_type="expense_category",
                entity_id=category_id,
                old={"name": existing.name, "expense_type": existing.expense_type, "is_active": existing.is_active},
            )
