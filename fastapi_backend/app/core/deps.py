"""FastAPI dependencies: cookie sessions, CSRF checks, user and Super Admin auth."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import constant_time_equals, hash_token
from app.models import PlatformAdmin, PlatformAdminSession, User, UserSession
from app.services.settings_store import get_platform_settings

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return request.client.host[:64] if request.client else None


@dataclass
class AuthContext:
    user: User
    session: UserSession


@dataclass
class AdminAuthContext:
    admin: PlatformAdmin
    session: PlatformAdminSession


def _unauthorized(detail: str = "Not authenticated. Please sign in.") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Cookie"},
    )


def _check_csrf(request: Request, session, csrf_cookie_name: str) -> None:
    if request.method.upper() not in UNSAFE_METHODS:
        return
    header = request.headers.get("x-csrf-token") or ""
    cookie = request.cookies.get(csrf_cookie_name) or ""
    if (
        not header
        or not cookie
        or not constant_time_equals(header, cookie)
        or not constant_time_equals(hash_token(header), session.csrf_token_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed. Please refresh the page and try again.",
        )


def get_auth(request: Request, db: Session = Depends(get_db)) -> AuthContext:
    raw_token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if not raw_token:
        raise _unauthorized()

    session = (
        db.query(UserSession)
        .filter(UserSession.token_hash == hash_token(raw_token))
        .first()
    )
    if session is None or session.revoked_at is not None:
        raise _unauthorized()

    now = now_utc()
    if session.expires_at <= now:
        session.revoked_at = now
        db.commit()
        raise _unauthorized("Your session has expired. Please sign in again.")

    policy = get_platform_settings(db)
    if session.remember_me:
        idle_limit = timedelta(days=max(1, int(policy.get("remember_me_idle_days", 7))))
    else:
        idle_limit = timedelta(minutes=max(1, int(policy.get("session_idle_minutes", 10))))
    if now - session.last_seen_at > idle_limit:
        session.revoked_at = now
        db.commit()
        raise _unauthorized("Your session was locked after inactivity. Please sign in again.")

    user = db.query(User).filter(User.id == session.user_id).first()
    if user is None:
        raise _unauthorized()

    if user.account_status == "suspended":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account has been suspended. Please contact platform support.",
        )
    if user.account_status == "inactive":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account has been deactivated. Please contact platform support.",
        )
    if policy.get("require_email_verification", True) and not user.email_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email address before continuing.",
        )

    _check_csrf(request, session, settings.CSRF_COOKIE_NAME)

    session.last_seen_at = now
    db.commit()
    return AuthContext(user=user, session=session)


def get_current_user(auth: AuthContext = Depends(get_auth)) -> User:
    return auth.user


def get_admin_auth(request: Request, db: Session = Depends(get_db)) -> AdminAuthContext:
    raw_token = request.cookies.get(settings.ADMIN_SESSION_COOKIE_NAME)
    if not raw_token:
        raise _unauthorized("Admin authentication required.")

    session = (
        db.query(PlatformAdminSession)
        .filter(PlatformAdminSession.token_hash == hash_token(raw_token))
        .first()
    )
    if session is None or session.revoked_at is not None:
        raise _unauthorized("Admin authentication required.")

    now = now_utc()
    if session.expires_at <= now:
        session.revoked_at = now
        db.commit()
        raise _unauthorized("Admin session has expired. Please sign in again.")

    policy = get_platform_settings(db)
    idle_limit = timedelta(minutes=max(1, int(policy.get("session_idle_minutes", 10))))
    if now - session.last_seen_at > idle_limit:
        session.revoked_at = now
        db.commit()
        raise _unauthorized("Admin session was locked after inactivity. Please sign in again.")

    admin = db.query(PlatformAdmin).filter(PlatformAdmin.id == session.admin_id).first()
    if admin is None or not admin.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This platform administrator account is disabled.",
        )

    _check_csrf(request, session, settings.ADMIN_CSRF_COOKIE_NAME)

    session.last_seen_at = now
    db.commit()
    return AdminAuthContext(admin=admin, session=session)


CurrentAuth = Annotated[AuthContext, Depends(get_auth)]
CurrentUser = Annotated[User, Depends(get_current_user)]
CurrentAdmin = Annotated[AdminAuthContext, Depends(get_admin_auth)]
