"""Super Admin authentication (separate accounts, cookies, sessions and CSRF)."""

from __future__ import annotations

import math
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import AdminAuthContext, client_ip, get_admin_auth, now_utc
from app.core.rate_limit import check_rate_limit
from app.core.security import password_hasher
from app.models import PlatformAdmin
from app.schemas import AdminLoginRequest
from app.services.audit import log_platform_audit
from app.services.auth_utils import (
    clear_admin_cookies,
    cookie_max_age_for,
    create_admin_session,
    set_admin_cookies,
)
from app.services.common import normalize_email
from app.services.serializers import serialize_admin
from app.services.settings_store import get_platform_settings

router = APIRouter(prefix="/admin/auth", tags=["admin-auth"])


@router.post("/login")
def admin_login(payload: AdminLoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = client_ip(request)
    check_rate_limit(f"admin-login:{ip}", 20, 300)
    policy = get_platform_settings(db)
    now = now_utc()
    email = normalize_email(payload.email)
    admin = db.query(PlatformAdmin).filter(PlatformAdmin.email == email).first()

    if admin is None:
        password_hasher.dummy_verify(payload.password)
        log_platform_audit(
            db, None, "admin.login_failed", admin_email=email, ip_address=ip,
            details="Unknown administrator email",
        )
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    if admin.locked_until is not None and admin.locked_until > now:
        remaining = max(1, math.ceil((admin.locked_until - now).total_seconds() / 60))
        raise HTTPException(
            status_code=423,
            detail=f"Too many failed sign-in attempts. Please try again in about {remaining} minute(s).",
        )

    if not password_hasher.verify(admin.password_hash, payload.password):
        admin.failed_login_attempts = (admin.failed_login_attempts or 0) + 1
        max_attempts = max(1, int(policy.get("max_failed_logins", 5)))
        if admin.failed_login_attempts >= max_attempts:
            lock_minutes = max(1, int(policy.get("lockout_minutes", 15)))
            admin.locked_until = now + timedelta(minutes=lock_minutes)
            admin.failed_login_attempts = 0
            log_platform_audit(
                db, admin, "admin.login_locked", ip_address=ip,
                details=f"Admin account locked for {lock_minutes} minute(s) after failed attempts",
            )
            db.commit()
            raise HTTPException(
                status_code=423,
                detail=f"Too many failed sign-in attempts. Admin sign-in locked for {lock_minutes} minute(s).",
            )
        log_platform_audit(
            db, admin, "admin.login_failed", ip_address=ip,
            details=f"Wrong password ({admin.failed_login_attempts}/{max_attempts} attempts)",
        )
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    if not admin.is_active:
        raise HTTPException(status_code=403, detail="This administrator account is disabled.")

    if password_hasher.needs_rehash(admin.password_hash):
        admin.password_hash = password_hasher.hash(payload.password)
    admin.failed_login_attempts = 0
    admin.locked_until = None
    admin.last_login_at = now
    admin.updated_at = now

    raw_token, raw_csrf, session = create_admin_session(db, admin, request, policy)
    db.flush()
    log_platform_audit(db, admin, "admin.login", ip_address=ip, details="Signed in to Super Admin Panel")
    db.commit()

    max_age = cookie_max_age_for(session.expires_at)
    set_admin_cookies(response, raw_token, raw_csrf, max_age)
    return {"admin": serialize_admin(admin), "expires_in": max_age}


@router.post("/logout")
def admin_logout(
    request: Request,
    response: Response,
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    auth.session.revoked_at = now_utc()
    log_platform_audit(db, auth.admin, "admin.logout", ip_address=client_ip(request), details="Signed out")
    db.commit()
    clear_admin_cookies(response)
    return {"message": "Signed out of the Super Admin Panel."}


@router.get("/me")
def admin_me(auth: AdminAuthContext = Depends(get_admin_auth)):
    return serialize_admin(auth.admin)
