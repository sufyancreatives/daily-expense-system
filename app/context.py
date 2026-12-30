"""Composition root: builds repositories, services and their dependencies."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.config import AppPaths, build_paths
from app.database import Database, open_database
from app.repositories.audit_repository import AuditRepository
from app.repositories.category_repository import CategoryRepository
from app.repositories.expense_repository import ExpenseRepository
from app.repositories.income_repository import IncomeRepository
from app.repositories.ledger_repository import LedgerRepository
from app.repositories.loan_repository import LoanRepository
from app.repositories.settings_repository import SettingsRepository
from app.repositories.user_repository import UserRepository
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.backup_service import BackupService
from app.services.category_service import CategoryService
from app.services.dashboard_service import DashboardService
from app.services.expense_service import ExpenseService
from app.services.income_service import IncomeService
from app.services.loan_service import LoanService
from app.services.permission_service import PermissionService
from app.services.report_service import ReportService
from app.services.security import PasswordHasherService
from app.services.settings_service import SettingsService
from app.services.user_service import UserService
from app.utils.date_helpers import Period, current_month


@dataclass
class AppContext:
    paths: AppPaths
    db: Database
    period: Period
    permissions: PermissionService
    audit: AuditService
    settings: SettingsService
    hasher: PasswordHasherService
    auth: AuthService
    users: UserService
    categories: CategoryService
    income: IncomeService
    expenses: ExpenseService
    loans: LoanService
    dashboard: DashboardService
    reports: ReportService
    backup: BackupService
    repos: dict = field(default_factory=dict)

    @property
    def actor(self):
        return self.auth.current_user

    def ensure_recurring_bills(self, month_key: str) -> int:
        """Create this (or a future) month's recurring bills for permitted users.

        Past months are never touched, and the setting can switch automation off.
        """
        actor = self.auth.current_user
        if actor is None or not actor.can("expenses.create"):
            return 0
        if not self.settings.get_bool("auto_generate_recurring", True):
            return 0
        if month_key < current_month():
            return 0
        return self.expenses.generate_recurring_for_month(actor, month_key)


def build_context(paths: AppPaths | None = None) -> AppContext:
    paths = paths or build_paths()
    db = open_database(paths.db_path)

    # repositories
    user_repo = UserRepository(db)
    category_repo = CategoryRepository(db)
    income_repo = IncomeRepository(db)
    expense_repo = ExpenseRepository(db)
    loan_repo = LoanRepository(db)
    ledger_repo = LedgerRepository(db)
    audit_repo = AuditRepository(db)
    settings_repo = SettingsRepository(db)

    # core services
    permissions = PermissionService()
    audit = AuditService(db, audit_repo, permissions)
    settings = SettingsService(db, settings_repo, audit, permissions)
    hasher = PasswordHasherService()
    auth = AuthService(db, user_repo, settings, audit, hasher)
    users = UserService(db, user_repo, audit, permissions, settings, hasher)
    categories = CategoryService(db, category_repo, audit, permissions)
    income = IncomeService(db, income_repo, category_repo, ledger_repo, audit, permissions)
    expenses = ExpenseService(db, expense_repo, category_repo, ledger_repo, audit, permissions)
    loans = LoanService(db, loan_repo, audit, permissions)
    dashboard = DashboardService(
        ledger_repo, income_repo, expense_repo, loan_repo, settings, permissions
    )
    reports = ReportService(
        db, paths, ledger_repo, income_repo, expense_repo, loan_repo, settings, audit, permissions
    )
    backup = BackupService(db, settings, audit, permissions, paths)

    # Password re-confirmation for sensitive actions (restore, security settings).
    verify = lambda user_id, password: auth.verify_current_password(user_id, password)  # noqa: E731
    settings.password_verifier = verify
    backup.password_verifier = verify

    context = AppContext(
        paths=paths,
        db=db,
        period=Period.for_month(current_month()),
        permissions=permissions,
        audit=audit,
        settings=settings,
        hasher=hasher,
        auth=auth,
        users=users,
        categories=categories,
        income=income,
        expenses=expenses,
        loans=loans,
        dashboard=dashboard,
        reports=reports,
        backup=backup,
        repos={
            "users": user_repo,
            "categories": category_repo,
            "income": income_repo,
            "expenses": expense_repo,
            "loans": loan_repo,
            "ledger": ledger_repo,
            "audit": audit_repo,
            "settings": settings_repo,
        },
    )
    return context
