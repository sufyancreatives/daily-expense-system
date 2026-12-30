"""Session creation, cookie helpers and session revocation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import Request, Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import generate_token, hash_token
from app.models import PlatformAdmin, PlatformAdminSession, User, UserSession

ADMIN_SESSION_HOURS = 8


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _user_agent(request: Request) -> str:
    return (request.headers.get("user-agent") or "")[:255]


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return request.client.host[:64] if request.client else None


def create_user_session(
    db: Session, user: User, request: Request, remember_me: bool, policy: dict
) -> tuple[str, str, UserSession]:
    now = now_utc()
    raw_token = generate_token(32)
    raw_csrf = generate_token(24)
    if remember_me:
        expires_at = now + timedelta(days=max(1, int(policy.get("remember_me_days", 30))))
    else:
        expires_at = now + timedelta(hours=max(1, int(policy.get("session_absolute_hours", 12))))
    session = UserSession(
        user_id=user.id,
        token_hash=hash_token(raw_token),
        csrf_token_hash=hash_token(raw_csrf),
        remember_me=bool(remember_me),
        ip_address=_client_ip(request),
        user_agent=_user_agent(request),
        expires_at=expires_at,
        last_seen_at=now,
        created_at=now,
    )
    db.add(session)
    return raw_token, raw_csrf, session


def create_admin_session(
    db: Session, admin: PlatformAdmin, request: Request, policy: dict
) -> tuple[str, str, PlatformAdminSession]:
    now = now_utc()
    raw_token = generate_token(32)
    raw_csrf = generate_token(24)
    expires_at = now + timedelta(hours=ADMIN_SESSION_HOURS)
    session = PlatformAdminSession(
        admin_id=admin.id,
        token_hash=hash_token(raw_token),
        csrf_token_hash=hash_token(raw_csrf),
        ip_address=_client_ip(request),
        user_agent=_user_agent(request),
        expires_at=expires_at,
        last_seen_at=now,
        created_at=now,
    )
    db.add(session)
    return raw_token, raw_csrf, session


def _cookie_max_age(expires_at: datetime) -> int:
    delta = (expires_at - now_utc()).total_seconds()
    return max(60, int(delta))


def set_user_cookies(response: Response, raw_token: str, raw_csrf: str, max_age: int) -> None:
    common = dict(
        max_age=max_age,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
        path="/",
    )
    response.set_cookie(settings.SESSION_COOKIE_NAME, raw_token, httponly=True, **common)
    response.set_cookie(settings.CSRF_COOKIE_NAME, raw_csrf, httponly=False, **common)


def clear_user_cookies(response: Response) -> None:
    for name in (settings.SESSION_COOKIE_NAME, settings.CSRF_COOKIE_NAME):
        response.delete_cookie(name, path="/", secure=settings.COOKIE_SECURE, samesite="lax")


def set_admin_cookies(response: Response, raw_token: str, raw_csrf: str, max_age: int) -> None:
    common = dict(
        max_age=max_age,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
        path="/",
    )
    response.set_cookie(settings.ADMIN_SESSION_COOKIE_NAME, raw_token, httponly=True, **common)
    response.set_cookie(settings.ADMIN_CSRF_COOKIE_NAME, raw_csrf, httponly=False, **common)


def clear_admin_cookies(response: Response) -> None:
    for name in (settings.ADMIN_SESSION_COOKIE_NAME, settings.ADMIN_CSRF_COOKIE_NAME):
        response.delete_cookie(name, path="/", secure=settings.COOKIE_SECURE, samesite="lax")


def revoke_user_sessions(db: Session, user_id: int, except_id: int | None = None) -> int:
    now = now_utc()
    query = db.query(UserSession).filter(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
    if except_id is not None:
        query = query.filter(UserSession.id != except_id)
    return query.update({UserSession.revoked_at: now}, synchronize_session=False)


def revoke_admin_sessions(db: Session, admin_id: int, except_id: int | None = None) -> int:
    now = now_utc()
    query = db.query(PlatformAdminSession).filter(
        PlatformAdminSession.admin_id == admin_id,
        PlatformAdminSession.revoked_at.is_(None),
    )
    if except_id is not None:
        query = query.filter(PlatformAdminSession.id != except_id)
    return query.update({PlatformAdminSession.revoked_at: now}, synchronize_session=False)


def cookie_max_age_for(expires_at: datetime) -> int:
    return _cookie_max_age(expires_at)
