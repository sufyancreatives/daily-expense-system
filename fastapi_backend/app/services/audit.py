"""Audit logging helpers (tenant-scoped audit_logs + platform_audit_logs)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog, PlatformAdmin, PlatformAuditLog, User


def json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_safe(v) for v in value]
    return str(value)


def log_audit(
    db: Session,
    user_id: int,
    action: str,
    entity_type: str | None = None,
    entity_id: int | None = None,
    old: dict | None = None,
    new: dict | None = None,
    details: str | None = None,
    ip_address: str | None = None,
) -> AuditLog:
    """Stage a tenant audit log row. Caller commits."""
    row = AuditLog(
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        old_values=json_safe(old) if old is not None else None,
        new_values=json_safe(new) if new is not None else None,
        details=(details or None),
        ip_address=ip_address,
    )
    db.add(row)
    return row


def log_platform_audit(
    db: Session,
    admin: PlatformAdmin | None,
    action: str,
    target_user: User | None = None,
    details: str | None = None,
    ip_address: str | None = None,
    admin_email: str | None = None,
    target_user_id: int | None = None,
    target_email: str | None = None,
) -> PlatformAuditLog:
    """Stage a platform (Super Admin) audit log row. Caller commits."""
    row = PlatformAuditLog(
        admin_id=admin.id if admin is not None else None,
        admin_email=admin.email if admin is not None else admin_email,
        action=action,
        target_user_id=target_user.id if target_user is not None else target_user_id,
        target_email=target_user.email if target_user is not None else target_email,
        details=details,
        ip_address=ip_address,
    )
    db.add(row)
    return row
