"""First-run bootstrap: default platform settings, super admin, per-user defaults."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import password_hasher
from app.models import (
    ExpenseCategory,
    IncomeCategory,
    PlatformAdmin,
    PlatformSetting,
    User,
)
from app.services.common import normalize_email
from app.services.settings_store import PLATFORM_DEFAULTS

DEFAULT_INCOME_CATEGORIES = ["Salary", "Business", "Freelance", "Rental Income", "Other Income"]
DEFAULT_FIXED_CATEGORIES = [
    "Rent",
    "Utilities",
    "Internet & Phone",
    "School Fees",
    "Loan Installment",
    "Other Fixed",
]
DEFAULT_DAILY_CATEGORIES = [
    "Groceries",
    "Transport",
    "Food & Dining",
    "Health",
    "Shopping",
    "Education",
    "Other Daily",
]


def ensure_platform_defaults(db: Session) -> None:
    """Insert default platform_settings rows on first run (no-op afterwards)."""
    if db.query(PlatformSetting).count() > 0:
        return
    for key, value in PLATFORM_DEFAULTS.items():
        if isinstance(value, bool):
            raw = "true" if value else "false"
        else:
            raw = str(value)
        db.add(PlatformSetting(setting_key=key, setting_value=raw))


def create_default_categories(db: Session, user_id: int) -> None:
    """Create the default categories for a user if they are missing."""
    existing_income = {
        name for (name,) in db.query(IncomeCategory.name).filter(IncomeCategory.user_id == user_id).all()
    }
    for name in DEFAULT_INCOME_CATEGORIES:
        if name not in existing_income:
            db.add(IncomeCategory(user_id=user_id, name=name))
    existing_expense = {
        (name, etype)
        for name, etype in db.query(ExpenseCategory.name, ExpenseCategory.expense_type)
        .filter(ExpenseCategory.user_id == user_id)
        .all()
    }
    for name in DEFAULT_FIXED_CATEGORIES:
        if (name, "fixed") not in existing_expense:
            db.add(ExpenseCategory(user_id=user_id, name=name, expense_type="fixed"))
    for name in DEFAULT_DAILY_CATEGORIES:
        if (name, "daily") not in existing_expense:
            db.add(ExpenseCategory(user_id=user_id, name=name, expense_type="daily"))


def bootstrap_platform_admin(db: Session) -> PlatformAdmin | None:
    """Create the initial Super Admin from env vars when platform_admins is empty."""
    if db.query(PlatformAdmin).count() > 0:
        return None
    email = normalize_email(settings.SUPER_ADMIN_EMAIL)
    admin = PlatformAdmin(
        full_name=settings.SUPER_ADMIN_NAME or "Platform Administrator",
        email=email,
        password_hash=password_hasher.hash(settings.SUPER_ADMIN_PASSWORD),
        is_active=True,
    )
    db.add(admin)
    print(f"[HomeFlow] Super Admin bootstrapped: {email} (password from SUPER_ADMIN_PASSWORD)")
    return admin


def bootstrap(db: Session) -> None:
    ensure_platform_defaults(db)
    bootstrap_platform_admin(db)
    db.commit()


def ensure_user_defaults(db: Session, user_id: int) -> None:
    """Make sure default categories exist for a user (no commit)."""
    create_default_categories(db, user_id)
