"""Public, unauthenticated platform endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.services.email import email_is_configured, email_transport
from app.services.settings_store import get_platform_settings

router = APIRouter(prefix="/public", tags=["public"])


@router.get("/config")
def public_config(db: Session = Depends(get_db)):
    p = get_platform_settings(db)
    return {
        "platform_name": p["platform_name"],
        "platform_logo_url": p["platform_logo_url"],
        "registration_enabled": p["registration_enabled"],
        "require_email_verification": p["require_email_verification"],
        "maintenance_mode": p["maintenance_mode"],
        "announcement": p["announcement"],
        "support_access_enabled": p["support_access_enabled"],
        "email_configured": email_is_configured(),
        "email_transport": email_transport(),
        "environment": settings.APP_ENV,
        "is_dev": settings.is_dev,
    }


@router.get("/password-policy")
def public_password_policy(db: Session = Depends(get_db)):
    p = get_platform_settings(db)
    return {
        "min_length": p["password_min_length"],
        "require_upper": p["password_require_upper"],
        "require_lower": p["password_require_lower"],
        "require_digit": p["password_require_digit"],
        "require_symbol": p["password_require_symbol"],
    }
