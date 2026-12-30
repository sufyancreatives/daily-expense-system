"""Application settings service (household profile, financial and security options)."""
from __future__ import annotations

from typing import Callable

from app.database import DEFAULT_SETTINGS, Database
from app.errors import AuthenticationError, ValidationError
from app.repositories.settings_repository import SettingsRepository
from app.services.audit_service import AuditService
from app.services.permission_service import PermissionService
from app.utils.date_helpers import now_iso
from app.utils.formatters import to_decimal
from app.utils.validators import validate_amount, validate_date, validate_optional_text

# key -> (min, max, default)
SECURITY_LIMITS = {
    "session_timeout_minutes": (1, 240, 10),
    "max_failed_logins": (3, 20, 5),
    "lockout_minutes": (1, 1440, 15),
    "min_password_length": (8, 64, 10),
    "backup_reminder_days": (0, 365, 7),
}


class SettingsService:
    def __init__(
        self,
        db: Database,
        repo: SettingsRepository,
        audit: AuditService,
        permissions: PermissionService,
    ):
        self.db = db
        self.repo = repo
        self.audit = audit
        self.permissions = permissions
        # Wired by the application context; used for password re-confirmation
        # before sensitive settings are changed.
        self.password_verifier: Callable[[int, str], bool] | None = None

    # -- raw accessors (no permission check; used for non-sensitive reads) ----
    def get(self, key: str, default: str | None = None) -> str:
        value = self.repo.get(key)
        if value is None:
            return DEFAULT_SETTINGS.get(key, default if default is not None else "")
        return value

    def get_int(self, key: str, default: int = 0) -> int:
        try:
            return int(float(self.get(key, str(default))))
        except (TypeError, ValueError):
            return default

    def get_bool(self, key: str, default: bool = False) -> bool:
        raw = str(self.get(key, "1" if default else "0")).strip().lower()
        return raw in {"1", "true", "yes", "on"}

    def set_internal(self, key: str, value) -> None:
        """Persist an internal flag (e.g. last backup time) without auditing."""
        with self.db.transaction():
            self.repo.upsert(key, str(value), now_iso())

    def snapshot(self) -> dict[str, str]:
        merged = dict(DEFAULT_SETTINGS)
        merged.update(self.repo.all())
        return merged

    # -- household profile ----------------------------------------------------
    def household(self, actor) -> dict:
        self.permissions.require(actor, "settings.manage")
        return {
            "household_name": self.get("household_name", "My Household"),
            "currency": self.get("currency", "PKR"),
            "theme": self.get("theme", "light"),
        }

    def update_household(self, actor, household_name, theme) -> dict:
        self.permissions.require(actor, "settings.manage")
        name = validate_optional_text(household_name, "Household name", 60).strip()
        if not name:
            raise ValidationError("Household name is required.")
        theme = str(theme or "light").strip().lower()
        if theme not in {"light", "dark"}:
            raise ValidationError("Theme must be Light or Dark.")
        old = self.household(actor)
        new = {"household_name": name, "currency": "PKR", "theme": theme}
        with self.db.transaction():
            ts = now_iso()
            self.repo.upsert("household_name", name, ts)
            self.repo.upsert("currency", "PKR", ts)
            self.repo.upsert("theme", theme, ts)
            self.audit.log(
                "settings.household_updated",
                actor_id=actor.id,
                entity_type="settings",
                old=old,
                new=new,
            )
        return new

    # -- financial options ----------------------------------------------------
    def financial(self, actor) -> dict:
        self.permissions.require(actor, "settings.manage")
        return {
            "opening_cash_balance": self.get("opening_cash_balance", "0"),
            "opening_balance_date": self.get("opening_balance_date", ""),
            "auto_generate_recurring": self.get_bool("auto_generate_recurring", True),
        }

    def update_financial(
        self, actor, opening_cash_balance, opening_balance_date, auto_generate_recurring: bool
    ) -> dict:
        self.permissions.require(actor, "settings.manage")
        balance = validate_amount(opening_cash_balance, "Opening cash balance", allow_zero=True)
        date_value = validate_date(opening_balance_date, "Opening balance date", allow_empty=True)
        if balance > 0 and not date_value:
            raise ValidationError("Choose the date from which the opening cash balance applies.")
        if not date_value:
            date_value = ""
        old = self.financial(actor)
        new = {
            "opening_cash_balance": f"{balance:.2f}",
            "opening_balance_date": date_value,
            "auto_generate_recurring": bool(auto_generate_recurring),
        }
        with self.db.transaction():
            ts = now_iso()
            self.repo.upsert("opening_cash_balance", new["opening_cash_balance"], ts)
            self.repo.upsert("opening_balance_date", date_value, ts)
            self.repo.upsert("auto_generate_recurring", "1" if auto_generate_recurring else "0", ts)
            self.audit.log(
                "settings.financial_updated",
                actor_id=actor.id,
                entity_type="settings",
                old=old,
                new=new,
            )
        return new

    # -- security & session options ------------------------------------------
    def security(self, actor) -> dict:
        self.permissions.require(actor, "settings.manage")
        data = {key: self.get_int(key, default) for key, (_, _, default) in SECURITY_LIMITS.items()}
        return data

    def update_security(
        self,
        actor,
        *,
        password: str,
        session_timeout_minutes,
        max_failed_logins,
        lockout_minutes,
        min_password_length,
        backup_reminder_days,
    ) -> dict:
        """Change security options. Requires the admin's current password."""
        self.permissions.require(actor, "settings.manage")
        if self.password_verifier is None or not self.password_verifier(actor.id, password or ""):
            raise AuthenticationError("Password confirmation failed. Security settings were not changed.")

        cleaned: dict[str, int] = {}
        labels = {
            "session_timeout_minutes": "Session timeout",
            "max_failed_logins": "Maximum failed logins",
            "lockout_minutes": "Lockout duration",
            "min_password_length": "Minimum password length",
            "backup_reminder_days": "Backup reminder",
        }
        submitted = {
            "session_timeout_minutes": session_timeout_minutes,
            "max_failed_logins": max_failed_logins,
            "lockout_minutes": lockout_minutes,
            "min_password_length": min_password_length,
            "backup_reminder_days": backup_reminder_days,
        }
        for key, raw in submitted.items():
            low, high, _ = SECURITY_LIMITS[key]
            try:
                number = int(raw)
            except (TypeError, ValueError) as exc:
                raise ValidationError(f"{labels[key]} must be a whole number.") from exc
            if not (low <= number <= high):
                raise ValidationError(f"{labels[key]} must be between {low} and {high}.")
            cleaned[key] = number

        old = {key: self.get_int(key, default) for key, (_, _, default) in SECURITY_LIMITS.items()}
        with self.db.transaction():
            ts = now_iso()
            for key, value in cleaned.items():
                self.repo.upsert(key, str(value), ts)
            self.audit.log(
                "settings.security_updated",
                actor_id=actor.id,
                entity_type="settings",
                old=old,
                new=cleaned,
            )
        return cleaned

    # -- convenience ----------------------------------------------------------
    def session_timeout_minutes(self) -> int:
        value = self.get_int("session_timeout_minutes", 10)
        return max(1, value)

    def max_failed_logins(self) -> int:
        return max(1, self.get_int("max_failed_logins", 5))

    def lockout_minutes(self) -> int:
        return max(1, self.get_int("lockout_minutes", 15))

    def min_password_length(self) -> int:
        return max(8, self.get_int("min_password_length", 10))

    def backup_reminder_days(self) -> int:
        return max(0, self.get_int("backup_reminder_days", 7))
