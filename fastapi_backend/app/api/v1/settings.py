"""Per-user settings, privacy/support-access controls and in-app notifications."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import AuthContext, client_ip, get_auth, now_utc
from app.models import PlatformAdmin, SupportAccessGrant, UserNotification
from app.schemas import UserSettingsUpdate
from app.services.audit import log_audit
from app.services.common import (
    ALLOWED_CURRENCIES,
    ALLOWED_TIMEZONES,
    DATE_FORMATS,
    D,
    THEMES,
    iso,
    money,
)
from app.services.settings_store import (
    get_platform_settings,
    get_user_settings,
    set_user_settings,
)

router = APIRouter(tags=["settings"])


def _settings_payload(db: Session, user_id: int) -> dict:
    us = get_user_settings(db, user_id)
    platform = get_platform_settings(db)
    return {
        "household_name": us["household_name"],
        "currency": us["currency"],
        "timezone": us["timezone"],
        "theme": us["theme"],
        "date_format": us["date_format"],
        "opening_balance": us["opening_balance"],
        "notify_security": bool(us["notify_security"]),
        "notify_monthly_summary": bool(us["notify_monthly_summary"]),
        "support_access_consent": bool(us["support_access_consent"]),
        "support_access_enabled": bool(platform.get("support_access_enabled", True)),
        "options": {
            "currencies": ALLOWED_CURRENCIES,
            "timezones": ALLOWED_TIMEZONES,
            "date_formats": DATE_FORMATS,
            "themes": THEMES,
        },
    }


@router.get("/settings")
def get_settings(auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    return _settings_payload(db, auth.user.id)


@router.put("/settings")
def update_settings(
    payload: UserSettingsUpdate,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    uid = auth.user.id
    data = payload.model_dump(exclude_unset=True)
    old = get_user_settings(db, uid)
    updates: dict = {}

    for key in ("household_name", "theme", "date_format", "notify_security", "notify_monthly_summary"):
        if key in data and data[key] is not None:
            updates[key] = data[key]
    if "currency" in data and data["currency"] is not None:
        cur = data["currency"].strip().upper()
        if cur not in ALLOWED_CURRENCIES:
            raise HTTPException(status_code=400, detail="Unsupported currency.")
        updates["currency"] = cur
    if "timezone" in data and data["timezone"] is not None:
        if data["timezone"] not in ALLOWED_TIMEZONES:
            raise HTTPException(status_code=400, detail="Unsupported timezone.")
        updates["timezone"] = data["timezone"]
    if "opening_balance" in data:
        value = data["opening_balance"]
        updates["opening_balance"] = money(D(value)) if value is not None else None
    if "support_access_consent" in data and data["support_access_consent"] is not None:
        consent = bool(data["support_access_consent"])
        updates["support_access_consent"] = consent
        if not consent:
            # Withdrawing consent immediately revokes any active support-access grant.
            now = now_utc()
            active = (
                db.query(SupportAccessGrant)
                .filter(
                    SupportAccessGrant.user_id == uid,
                    SupportAccessGrant.revoked_at.is_(None),
                    SupportAccessGrant.expires_at > now,
                )
                .all()
            )
            for grant in active:
                grant.revoked_at = now
                grant.revoked_by = "user"
            if active:
                log_audit(
                    db, uid, "support_access.revoked_by_user", "support_access", None,
                    details=f"Consent withdrawn - {len(active)} active support grant(s) revoked",
                    ip_address=client_ip(request),
                )

    if not updates:
        raise HTTPException(status_code=400, detail="No changes were provided.")

    set_user_settings(db, uid, updates)
    new = get_user_settings(db, uid)
    changed = {
        k: {"old": old.get(k), "new": new.get(k)}
        for k in updates
        if str(old.get(k)) != str(new.get(k))
    }
    log_audit(
        db, uid, "settings.updated", "user_settings", uid,
        old={k: v["old"] for k, v in changed.items()},
        new={k: v["new"] for k, v in changed.items()},
        ip_address=client_ip(request),
    )
    db.commit()
    return _settings_payload(db, uid)


# ---------------------------------------------------------------------------
# Support access - user side
# ---------------------------------------------------------------------------
@router.get("/support/grants")
def my_support_grants(auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    now = now_utc()
    rows = (
        db.query(SupportAccessGrant, PlatformAdmin.full_name, PlatformAdmin.email)
        .outerjoin(PlatformAdmin, PlatformAdmin.id == SupportAccessGrant.admin_id)
        .filter(
            SupportAccessGrant.user_id == auth.user.id,
            SupportAccessGrant.revoked_at.is_(None),
            SupportAccessGrant.expires_at > now,
        )
        .order_by(SupportAccessGrant.created_at.desc())
        .all()
    )
    items = [
        {
            "id": grant.id,
            "admin_name": admin_name or "Platform Administrator",
            "admin_email": admin_email,
            "reason": grant.reason,
            "created_at": iso(grant.created_at),
            "expires_at": iso(grant.expires_at),
            "access_count": grant.access_count,
            "last_accessed_at": iso(grant.last_accessed_at),
        }
        for grant, admin_name, admin_email in rows
    ]
    us = get_user_settings(db, auth.user.id)
    return {
        "items": items,
        "total": len(items),
        "support_access_consent": bool(us["support_access_consent"]),
    }


@router.post("/support/grants/{grant_id}/revoke")
def revoke_my_support_grant(
    grant_id: int,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    grant = (
        db.query(SupportAccessGrant)
        .filter(SupportAccessGrant.id == grant_id, SupportAccessGrant.user_id == auth.user.id)
        .first()
    )
    if grant is None:
        raise HTTPException(status_code=404, detail="Support access grant not found.")
    now = now_utc()
    if grant.revoked_at is None and grant.expires_at > now:
        grant.revoked_at = now
        grant.revoked_by = "user"
        log_audit(
            db, auth.user.id, "support_access.revoked_by_user", "support_access", grant.id,
            details="Support access revoked by account owner", ip_address=client_ip(request),
        )
        db.commit()
    return {"message": "Support access revoked."}


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------
def _serialize_notification(row: UserNotification) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "message": row.message,
        "category": row.category,
        "created_at": iso(row.created_at),
        "read_at": iso(row.read_at),
    }


@router.get("/notifications")
def list_notifications(
    unread_only: bool = False,
    limit: int = Query(default=30, ge=1, le=100),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    base = db.query(UserNotification).filter(UserNotification.user_id == auth.user.id)
    unread_count = base.filter(UserNotification.read_at.is_(None)).count()
    q = base.filter(UserNotification.read_at.is_(None)) if unread_only else base
    rows = q.order_by(UserNotification.created_at.desc(), UserNotification.id.desc()).limit(limit).all()
    return {
        "items": [_serialize_notification(r) for r in rows],
        "total": len(rows),
        "unread_count": unread_count,
    }


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    row = (
        db.query(UserNotification)
        .filter(UserNotification.id == notification_id, UserNotification.user_id == auth.user.id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Notification not found.")
    if row.read_at is None:
        row.read_at = now_utc()
        db.commit()
    return _serialize_notification(row)


@router.post("/notifications/read-all")
def mark_all_notifications_read(auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    count = (
        db.query(UserNotification)
        .filter(UserNotification.user_id == auth.user.id, UserNotification.read_at.is_(None))
        .update({UserNotification.read_at: now_utc()}, synchronize_session=False)
    )
    db.commit()
    return {"message": f"Marked {count} notification(s) as read.", "updated": count}
