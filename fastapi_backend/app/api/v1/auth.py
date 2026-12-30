"""User authentication: registration, email verification, login, password reset, profile."""

from __future__ import annotations

import math
from datetime import timedelta
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import AuthContext, client_ip, get_auth, now_utc
from app.core.rate_limit import check_rate_limit
from app.core.security import generate_token, hash_token, password_hasher
from app.models import (
    AuditLog,
    EmailVerificationToken,
    PasswordResetToken,
    User,
    UserSession,
)
from app.schemas import (
    ChangeEmailRequest,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResendVerificationRequest,
    ResetPasswordRequest,
    UpdateProfileRequest,
    VerifyTokenRequest,
)
from app.services.audit import log_audit
from app.services.auth_utils import (
    clear_user_cookies,
    cookie_max_age_for,
    create_user_session,
    revoke_user_sessions,
    set_user_cookies,
)
from app.services.bootstrap import create_default_categories
from app.services.common import (
    current_month,
    iso,
    normalize_email,
    validate_password_policy,
)
from app.services.email import (
    EmailDeliveryError,
    EmailNotConfigured,
    email_is_configured,
    send_email_change_verification,
    send_password_reset_email,
    send_security_notification,
    send_verification_email,
)
from app.services.serializers import serialize_user
from app.services.settings_store import get_platform_settings, get_user_settings

router = APIRouter(prefix="/auth", tags=["auth"])

EMAIL_SETUP_ERROR = (
    "Email service is not configured, so verification and password-reset emails cannot be sent. "
    "Please ask the platform administrator to configure SMTP settings."
)


def _platform_name(db: Session) -> str:
    return get_platform_settings(db)["platform_name"]


def _frontend_link(path: str, token: str) -> str:
    return f"{settings.FRONTEND_URL.rstrip('/')}/{path.lstrip('/')}?token={quote(token)}"


def _dev_link_if_outbox(link: str, send_result: dict | None) -> str | None:
    if settings.is_dev and send_result and send_result.get("transport") == "outbox":
        return link
    return None


def _notify_security(db: Session, user: User, title: str, message: str) -> None:
    """Best-effort security notification email (never blocks the action)."""
    try:
        us = get_user_settings(db, user.id)
        if not us.get("notify_security", True):
            return
        send_security_notification(
            user.email, user.full_name, title, message, _platform_name(db)
        )
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Registration & email verification
# ---------------------------------------------------------------------------
@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request)
    check_rate_limit(f"register:{ip}", 10, 3600)
    policy = get_platform_settings(db)
    if not policy["registration_enabled"]:
        raise HTTPException(
            status_code=403,
            detail="New registrations are currently disabled. Please try again later.",
        )
    if payload.password != payload.confirm_password:
        raise HTTPException(status_code=400, detail="Passwords do not match.")
    if not payload.accept_terms:
        raise HTTPException(
            status_code=400,
            detail="You must accept the Terms of Service and Privacy Policy to create an account.",
        )

    email = normalize_email(payload.email)
    validate_password_policy(payload.password, policy, email)

    if db.query(User).filter(User.email == email).first() is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    now = now_utc()
    require_verification = bool(policy["require_email_verification"])
    user = User(
        full_name=payload.full_name,
        email=email,
        password_hash=password_hasher.hash(payload.password),
        email_verified=False,
        is_active=not require_verification,
        account_status="pending" if require_verification else "active",
        terms_accepted_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    create_default_categories(db, user.id)
    log_audit(db, user.id, "account.registered", "user", user.id, ip_address=ip)

    if not require_verification:
        db.commit()
        return {
            "message": "Account created. You can sign in now.",
            "email_sent": False,
            "verification_required": False,
            "dev_verification_url": None,
        }

    raw_token = generate_token(32)
    db.add(
        EmailVerificationToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=now + timedelta(hours=24),
            created_at=now,
        )
    )
    link = _frontend_link("/auth/verify-email", raw_token)
    try:
        send_result = send_verification_email(
            email, user.full_name, link, _platform_name(db)
        )
    except EmailNotConfigured:
        db.rollback()
        raise HTTPException(status_code=503, detail=EMAIL_SETUP_ERROR)
    except EmailDeliveryError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="We could not send the verification email right now. Please try again later.",
        )
    log_audit(db, user.id, "email.verification_sent", "user", user.id, ip_address=ip)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    return {
        "message": "Account created. Please check your email and verify your address before signing in.",
        "email_sent": True,
        "verification_required": True,
        "dev_verification_url": _dev_link_if_outbox(link, send_result),
    }


@router.post("/verify-email")
def verify_email(payload: VerifyTokenRequest, request: Request, db: Session = Depends(get_db)):
    now = now_utc()
    token_hash = hash_token(payload.token)
    row = (
        db.query(EmailVerificationToken)
        .filter(EmailVerificationToken.token_hash == token_hash)
        .first()
    )
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise HTTPException(
            status_code=400,
            detail="This verification link is invalid or has expired. Please request a new one.",
        )
    user = db.query(User).filter(User.id == row.user_id).first()
    if user is None:
        raise HTTPException(status_code=400, detail="This verification link is no longer valid.")

    # Single-use: invalidate this and any other outstanding verification tokens.
    db.query(EmailVerificationToken).filter(
        EmailVerificationToken.user_id == user.id,
        EmailVerificationToken.used_at.is_(None),
    ).update({EmailVerificationToken.used_at: now}, synchronize_session=False)

    user.email_verified = True
    if user.account_status == "pending":
        user.account_status = "active"
        user.is_active = True
    user.updated_at = now
    log_audit(db, user.id, "email.verified", "user", user.id, ip_address=client_ip(request))
    db.commit()
    return {
        "message": "Your email address has been verified. You can sign in now.",
        "verified": True,
    }


@router.post("/resend-verification")
def resend_verification(payload: ResendVerificationRequest, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request)
    check_rate_limit(f"resend-verification:{ip}", 10, 3600)
    if not email_is_configured():
        raise HTTPException(status_code=503, detail=EMAIL_SETUP_ERROR)

    generic = {
        "message": "If an unverified account exists for this email, a new verification link has been sent."
    }
    email = normalize_email(payload.email)
    user = db.query(User).filter(User.email == email).first()
    if user is None or user.email_verified or user.account_status in ("inactive", "suspended"):
        return generic

    now = now_utc()
    recent = (
        db.query(EmailVerificationToken)
        .filter(EmailVerificationToken.user_id == user.id)
        .order_by(EmailVerificationToken.created_at.desc())
        .all()
    )
    if recent and (now - recent[0].created_at) < timedelta(seconds=60):
        return generic  # silent cooldown (60 seconds)
    hour_ago = now - timedelta(hours=1)
    if sum(1 for t in recent if t.created_at >= hour_ago) >= 5:
        return generic

    raw_token = generate_token(32)
    db.add(
        EmailVerificationToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=now + timedelta(hours=24),
            created_at=now,
        )
    )
    link = _frontend_link("/auth/verify-email", raw_token)
    try:
        send_verification_email(user.email, user.full_name, link, _platform_name(db))
    except EmailNotConfigured:
        db.rollback()
        raise HTTPException(status_code=503, detail=EMAIL_SETUP_ERROR)
    except EmailDeliveryError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="We could not send the verification email right now. Please try again later.",
        )
    log_audit(db, user.id, "email.verification_resent", "user", user.id, ip_address=ip)
    db.commit()
    return generic


# ---------------------------------------------------------------------------
# Login / logout / me
# ---------------------------------------------------------------------------
@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = client_ip(request)
    check_rate_limit(f"login:{ip}", 30, 300)
    policy = get_platform_settings(db)
    now = now_utc()
    email = normalize_email(payload.email)
    user = db.query(User).filter(User.email == email).first()

    if user is None:
        password_hasher.dummy_verify(payload.password)
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    if user.locked_until is not None and user.locked_until > now:
        remaining = max(1, math.ceil((user.locked_until - now).total_seconds() / 60))
        raise HTTPException(
            status_code=423,
            detail=f"Too many failed sign-in attempts. Please try again in about {remaining} minute(s).",
        )

    if not password_hasher.verify(user.password_hash, payload.password):
        user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
        max_attempts = max(1, int(policy.get("max_failed_logins", 5)))
        if user.failed_login_attempts >= max_attempts:
            lock_minutes = max(1, int(policy.get("lockout_minutes", 15)))
            user.locked_until = now + timedelta(minutes=lock_minutes)
            user.failed_login_attempts = 0
            log_audit(
                db, user.id, "login.locked", "user", user.id,
                details="Account locked after too many failed sign-in attempts", ip_address=ip,
            )
            db.commit()
            raise HTTPException(
                status_code=423,
                detail=f"Too many failed sign-in attempts. Account locked for {lock_minutes} minute(s).",
            )
        log_audit(
            db, user.id, "login.failed", "user", user.id,
            details=f"Wrong password ({user.failed_login_attempts}/{max_attempts} attempts)", ip_address=ip,
        )
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    # Password is correct - check platform and account policy
    if user.account_status == "suspended":
        raise HTTPException(
            status_code=403,
            detail="This account has been suspended. Please contact platform support.",
        )
    if user.account_status == "inactive":
        raise HTTPException(
            status_code=403,
            detail="This account has been deactivated. Please contact platform support.",
        )
    if policy.get("require_email_verification", True) and not user.email_verified:
        raise HTTPException(
            status_code=403,
            detail="Please verify your email address before signing in.",
        )
    if user.account_status == "pending":
        # Verification is not required by current policy, so activate now.
        user.account_status = "active"
        user.is_active = True

    if password_hasher.needs_rehash(user.password_hash):
        user.password_hash = password_hasher.hash(payload.password)
    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    user.updated_at = now

    raw_token, raw_csrf, session = create_user_session(db, user, request, payload.remember_me, policy)
    db.flush()
    log_audit(db, user.id, "login.success", "user", user.id, details="Signed in", ip_address=ip)
    db.commit()

    max_age = cookie_max_age_for(session.expires_at)
    set_user_cookies(response, raw_token, raw_csrf, max_age)
    return {
        "user": serialize_user(user),
        "expires_in": max_age,
        "remember_me": bool(payload.remember_me),
    }


@router.post("/logout")
def logout(
    response: Response,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
    request: Request = None,
):
    auth.session.revoked_at = now_utc()
    log_audit(db, auth.user.id, "logout", "user", auth.user.id, ip_address=client_ip(request) if request else None)
    db.commit()
    clear_user_cookies(response)
    return {"message": "You have been signed out."}


@router.get("/me")
def me(auth: AuthContext = Depends(get_auth)):
    return serialize_user(auth.user)


# ---------------------------------------------------------------------------
# Profile, password, email change
# ---------------------------------------------------------------------------
@router.put("/profile")
def update_profile(
    payload: UpdateProfileRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    old = {"full_name": auth.user.full_name}
    auth.user.full_name = payload.full_name
    auth.user.updated_at = now_utc()
    log_audit(
        db, auth.user.id, "profile.updated", "user", auth.user.id,
        old=old, new={"full_name": auth.user.full_name}, ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(auth.user)
    return serialize_user(auth.user)


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    user = auth.user
    if not password_hasher.verify(user.password_hash, payload.current_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    if payload.new_password != payload.confirm_password:
        raise HTTPException(status_code=400, detail="New passwords do not match.")
    if payload.new_password == payload.current_password:
        raise HTTPException(status_code=400, detail="New password must be different from your current password.")
    policy = get_platform_settings(db)
    validate_password_policy(payload.new_password, policy, user.email)

    user.password_hash = password_hasher.hash(payload.new_password)
    user.updated_at = now_utc()
    revoke_user_sessions(db, user.id)
    log_audit(db, user.id, "password.changed", "user", user.id, ip_address=client_ip(request))
    db.commit()
    _notify_security(
        db, user, "Password changed",
        "Your password was changed. All active sessions have been signed out.",
    )
    clear_user_cookies(response)
    return {"message": "Password changed. Please sign in again with your new password."}


@router.post("/change-email")
def request_email_change(
    payload: ChangeEmailRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    user = auth.user
    if not password_hasher.verify(user.password_hash, payload.current_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    new_email = normalize_email(payload.new_email)
    if new_email == user.email:
        raise HTTPException(status_code=400, detail="That is already your email address.")
    if db.query(User).filter(User.email == new_email, User.id != user.id).first() is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    now = now_utc()
    raw_token = generate_token(32)
    user.pending_email = new_email
    user.pending_email_token_hash = hash_token(raw_token)
    user.pending_email_expires_at = now + timedelta(hours=24)
    user.updated_at = now
    link = _frontend_link("/auth/verify-email-change", raw_token)
    try:
        send_result = send_email_change_verification(
            new_email, user.full_name, link, _platform_name(db)
        )
    except EmailNotConfigured:
        db.rollback()
        raise HTTPException(status_code=503, detail=EMAIL_SETUP_ERROR)
    except EmailDeliveryError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="We could not send the verification email right now. Please try again later.",
        )
    log_audit(
        db, user.id, "email.change_requested", "user", user.id,
        new={"pending_email": new_email}, ip_address=client_ip(request),
    )
    db.commit()
    _notify_security(
        db, user, "Email change requested",
        f"A request was made to change your account email to {new_email}. "
        "The change takes effect only after confirming the link sent to the new address.",
    )
    return {
        "message": f"A confirmation link has been sent to {new_email}. Your email stays unchanged until you confirm it.",
        "pending_email": new_email,
        "dev_verification_url": _dev_link_if_outbox(link, send_result),
    }


@router.post("/verify-email-change")
def verify_email_change(
    payload: VerifyTokenRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    now = now_utc()
    token_hash = hash_token(payload.token)
    user = db.query(User).filter(User.pending_email_token_hash == token_hash).first()
    if (
        user is None
        or not user.pending_email
        or user.pending_email_expires_at is None
        or user.pending_email_expires_at <= now
    ):
        raise HTTPException(
            status_code=400,
            detail="This email change link is invalid or has expired. Please request a new one.",
        )
    old_email = user.email
    new_email = normalize_email(user.pending_email)
    if db.query(User).filter(User.email == new_email, User.id != user.id).first() is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    user.email = new_email
    user.email_verified = True
    user.pending_email = None
    user.pending_email_token_hash = None
    user.pending_email_expires_at = None
    if user.account_status == "pending":
        user.account_status = "active"
        user.is_active = True
    user.updated_at = now
    revoke_user_sessions(db, user.id)
    log_audit(
        db, user.id, "email.changed", "user", user.id,
        old={"email": old_email}, new={"email": new_email}, ip_address=client_ip(request),
    )
    db.commit()

    if get_user_settings(db, user.id).get("notify_security", True):
        try:
            send_security_notification(
                old_email, user.full_name, "Email address changed",
                f"The email address for your account was changed to {new_email}. All active sessions have been signed out.",
                _platform_name(db),
            )
        except Exception:
            pass
    clear_user_cookies(response)
    return {"message": "Email address updated. Please sign in again.", "email": new_email}


# ---------------------------------------------------------------------------
# Password reset
# ---------------------------------------------------------------------------
@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request)
    check_rate_limit(f"forgot-password:{ip}", 10, 3600)
    if not email_is_configured():
        raise HTTPException(status_code=503, detail=EMAIL_SETUP_ERROR)
    generic = {"message": "If an account exists for that email, a password reset link has been sent."}
    email = normalize_email(payload.email)
    user = db.query(User).filter(User.email == email).first()
    if user is None or user.account_status in ("inactive", "suspended"):
        return generic

    now = now_utc()
    recent = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.user_id == user.id)
        .order_by(PasswordResetToken.created_at.desc())
        .all()
    )
    if recent and (now - recent[0].created_at) < timedelta(seconds=60):
        return generic
    hour_ago = now - timedelta(hours=1)
    if sum(1 for t in recent if t.created_at >= hour_ago) >= 5:
        return generic

    raw_token = generate_token(32)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=now + timedelta(minutes=30),
            created_at=now,
        )
    )
    link = _frontend_link("/auth/reset-password", raw_token)
    try:
        send_password_reset_email(user.email, user.full_name, link, _platform_name(db))
    except EmailNotConfigured:
        db.rollback()
        raise HTTPException(status_code=503, detail=EMAIL_SETUP_ERROR)
    except EmailDeliveryError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="We could not send the password reset email right now. Please try again later.",
        )
    log_audit(db, user.id, "password.reset_requested", "user", user.id, ip_address=ip)
    db.commit()
    return generic


@router.post("/reset-password")
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    now = now_utc()
    token_hash = hash_token(payload.token)
    row = db.query(PasswordResetToken).filter(PasswordResetToken.token_hash == token_hash).first()
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise HTTPException(
            status_code=400,
            detail="This password reset link is invalid or has expired. Please request a new one.",
        )
    user = db.query(User).filter(User.id == row.user_id).first()
    if user is None:
        raise HTTPException(status_code=400, detail="This password reset link is no longer valid.")
    if payload.new_password != payload.confirm_password:
        raise HTTPException(status_code=400, detail="Passwords do not match.")
    policy = get_platform_settings(db)
    validate_password_policy(payload.new_password, policy, user.email)
    if password_hasher.verify(user.password_hash, payload.new_password):
        raise HTTPException(status_code=400, detail="New password must be different from your current password.")

    user.password_hash = password_hasher.hash(payload.new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    user.updated_at = now
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None)
    ).update({PasswordResetToken.used_at: now}, synchronize_session=False)
    revoke_user_sessions(db, user.id)
    log_audit(db, user.id, "password.reset", "user", user.id, ip_address=client_ip(request))
    db.commit()
    _notify_security(
        db, user, "Password reset",
        "Your password was reset and all active sessions were signed out. "
        "If you did not do this, contact platform support immediately.",
    )
    clear_user_cookies(response)
    return {"message": "Your password has been reset. You can sign in with your new password now."}


# ---------------------------------------------------------------------------
# Sessions & activity
# ---------------------------------------------------------------------------
def _serialize_session(row: UserSession, current_id: int) -> dict:
    return {
        "id": row.id,
        "ip_address": row.ip_address,
        "user_agent": row.user_agent,
        "remember_me": bool(row.remember_me),
        "created_at": iso(row.created_at),
        "last_seen_at": iso(row.last_seen_at),
        "expires_at": iso(row.expires_at),
        "current": row.id == current_id,
    }


@router.get("/sessions")
def list_sessions(auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    now = now_utc()
    rows = (
        db.query(UserSession)
        .filter(
            UserSession.user_id == auth.user.id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
        .order_by(UserSession.created_at.desc())
        .all()
    )
    return {"items": [_serialize_session(r, auth.session.id) for r in rows], "total": len(rows)}


@router.delete("/sessions/{session_id}")
def revoke_session(
    session_id: int,
    response: Response,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    row = (
        db.query(UserSession)
        .filter(UserSession.id == session_id, UserSession.user_id == auth.user.id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    if row.revoked_at is None:
        row.revoked_at = now_utc()
        log_audit(db, auth.user.id, "session.revoked", "session", row.id)
        db.commit()
    if row.id == auth.session.id:
        clear_user_cookies(response)
    return {"message": "Session signed out."}


@router.post("/sessions/revoke-others")
def revoke_other_sessions(auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    count = revoke_user_sessions(db, auth.user.id, except_id=auth.session.id)
    log_audit(db, auth.user.id, "sessions.revoked_others", "user", auth.user.id, details=f"{count} session(s) signed out")
    db.commit()
    return {"message": f"Signed out {count} other session(s).", "revoked": count}


@router.get("/activity")
def my_activity(
    limit: int = 30,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    limit = max(1, min(100, limit))
    rows = (
        db.query(AuditLog)
        .filter(AuditLog.user_id == auth.user.id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
        .all()
    )
    return {
        "items": [
            {
                "id": r.id,
                "action": r.action,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "created_at": iso(r.created_at),
                "ip_address": r.ip_address,
            }
            for r in rows
        ],
        "total": len(rows),
    }


@router.get("/context")
def auth_context(auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    """Extra context for the signed-in user (month defaults + unread notifications)."""
    us = get_user_settings(db, auth.user.id)
    return {
        "current_month": current_month(us.get("timezone")),
        "settings": us,
    }
