"""Platform settings and per-user settings storage (key/value with typed defaults)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.models import PlatformSetting, UserSetting, utcnow

# ---------------------------------------------------------------------------
# Platform settings
# ---------------------------------------------------------------------------
PLATFORM_DEFAULTS: dict[str, Any] = {
    "platform_name": "HomeFlow",
    "platform_logo_url": "",
    "registration_enabled": True,
    "require_email_verification": True,
    "maintenance_mode": False,
    "announcement": "",
    "password_min_length": 8,
    "password_require_upper": True,
    "password_require_lower": True,
    "password_require_digit": True,
    "password_require_symbol": True,
    "session_idle_minutes": 10,
    "session_absolute_hours": 12,
    "remember_me_days": 30,
    "remember_me_idle_days": 7,
    "max_failed_logins": 5,
    "lockout_minutes": 15,
    "support_access_enabled": True,
}


def _coerce(default: Any, raw: str | None) -> Any:
    if raw is None:
        return default
    if isinstance(default, bool):
        return str(raw).strip().lower() in ("1", "true", "yes", "on")
    if isinstance(default, int):
        try:
            return int(str(raw).strip())
        except ValueError:
            return default
    return raw


def get_platform_settings(db: Session) -> dict[str, Any]:
    result = dict(PLATFORM_DEFAULTS)
    rows = db.query(PlatformSetting).all()
    for row in rows:
        if row.setting_key in PLATFORM_DEFAULTS:
            result[row.setting_key] = _coerce(PLATFORM_DEFAULTS[row.setting_key], row.setting_value)
    return result


def _encode(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return ""
    return str(value)


def set_platform_settings(db: Session, updates: dict[str, Any]) -> None:
    now = utcnow()
    for key, value in updates.items():
        if key not in PLATFORM_DEFAULTS:
            continue
        encoded = _encode(value)
        row = db.query(PlatformSetting).filter(PlatformSetting.setting_key == key).first()
        if row is None:
            db.add(PlatformSetting(setting_key=key, setting_value=encoded, updated_at=now))
        else:
            row.setting_value = encoded
            row.updated_at = now


# ---------------------------------------------------------------------------
# User settings
# ---------------------------------------------------------------------------
USER_DEFAULTS: dict[str, Any] = {
    "household_name": "My Household",
    "currency": "PKR",
    "timezone": "Asia/Karachi",
    "theme": "light",
    "date_format": "DD/MM/YYYY",
    # opening_balance has no default: absent means "not configured"
    "notify_security": True,
    "notify_monthly_summary": False,
    "support_access_consent": False,
}

_BOOL_KEYS = {"notify_security", "notify_monthly_summary", "support_access_consent"}


def get_user_settings(db: Session, user_id: int) -> dict[str, Any]:
    result: dict[str, Any] = dict(USER_DEFAULTS)
    result["opening_balance"] = None
    rows = (
        db.query(UserSetting)
        .filter(UserSetting.user_id == user_id)
        .all()
    )
    for row in rows:
        key = row.setting_key
        raw = row.setting_value
        if key == "opening_balance":
            if raw is not None and str(raw).strip() != "":
                try:
                    result["opening_balance"] = f"{Decimal(str(raw)).quantize(Decimal('0.01')):.2f}"
                except Exception:
                    result["opening_balance"] = None
            continue
        if key in _BOOL_KEYS:
            result[key] = str(raw).strip().lower() in ("1", "true", "yes", "on")
        elif key in USER_DEFAULTS:
            if raw is not None:
                result[key] = raw
    return result


def set_user_settings(db: Session, user_id: int, updates: dict[str, Any]) -> None:
    now = utcnow()
    for key, value in updates.items():
        if key not in USER_DEFAULTS and key != "opening_balance":
            continue
        row = (
            db.query(UserSetting)
            .filter(UserSetting.user_id == user_id, UserSetting.setting_key == key)
            .first()
        )
        if value is None or (key == "opening_balance" and str(value).strip() == ""):
            if row is not None:
                db.delete(row)
            continue
        if isinstance(value, Decimal):
            raw = f"{value:.2f}"
        elif isinstance(value, bool):
            raw = "true" if value else "false"
        else:
            raw = str(value)
        if row is None:
            db.add(UserSetting(user_id=user_id, setting_key=key, setting_value=raw, updated_at=now))
        else:
            row.setting_value = raw
            row.updated_at = now
