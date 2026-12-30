"""Super Admin Panel API: dashboard, user management, platform settings, reports,
audit logs, support access and platform backups.

Privacy rule enforced here: the Super Admin only ever receives account-level
information and counts. Household financial records are never exposed through
admin user-management endpoints. The only exception is a time-limited, read-only,
explicitly consented, fully audited support-access session opened from the
support-access endpoints below.
"""

from __future__ import annotations

import shutil
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import AdminAuthContext, client_ip, get_admin_auth, now_utc
from app.core.rate_limit import check_rate_limit
from app.core.security import generate_token, hash_token
from app.models import (
    AuditLog,
    EmailVerificationToken,
    Expense,
    ExpenseCategory,
    ExpensePayment,
    Income,
    IncomeCategory,
    Loan,
    LoanTransaction,
    PasswordResetToken,
    PlatformAdmin,
    PlatformAuditLog,
    PlatformSetting,
    RecurringExpenseTemplate,
    SupportAccessGrant,
    User,
    UserNotification,
    UserSession,
    UserSetting,
)
from app.schemas import (
    AdminBackupRestoreRequest,
    AdminDeleteUserRequest,
    AdminUserActionRequest,
    PlatformSettingsUpdate,
    SupportAccessCreateRequest,
)
from app.services.audit import json_safe, log_audit, log_platform_audit
from app.services.auth_utils import (
    clear_admin_cookies,
    clear_user_cookies,
    revoke_user_sessions,
)
from app.services.backup import (
    BackupError,
    create_platform_backup,
    list_platform_backups,
    read_platform_backup_file,
    restore_platform_backup,
)
from app.services.calc import build_dashboard, build_monthly_report
from app.services.common import (
    current_month,
    iso,
    month_bounds,
    month_label,
)
from app.services.email import (
    EmailDeliveryError,
    EmailNotConfigured,
    email_is_configured,
    email_transport,
    send_account_status_email,
    send_password_reset_email,
    send_support_access_notice,
)
from app.services.exports import export_platform_report
from app.services.settings_store import (
    PLATFORM_DEFAULTS,
    get_platform_settings,
    get_user_settings,
    set_platform_settings,
)

router = APIRouter(prefix="/admin", tags=["admin"])

EMAIL_SETUP_ERROR = (
    "Email service is not configured, so password-reset emails cannot be sent. "
    "Configure SMTP settings in the server environment first."
)

STATUS_VALUES = ("active", "inactive", "suspended", "pending")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _get_user_or_404(db: Session, user_id: int) -> User:
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    return user


def _admin_user_row(user: User) -> dict:
    now = now_utc()
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "email_verified": bool(user.email_verified),
        "is_active": bool(user.is_active),
        "account_status": user.account_status,
        "last_login_at": iso(user.last_login_at),
        "is_locked": bool(user.locked_until and user.locked_until > now),
        "created_at": iso(user.created_at),
        "updated_at": iso(user.updated_at),
    }


def _active_session_count(db: Session, user_id: int) -> int:
    now = now_utc()
    return (
        db.query(func.count(UserSession.id))
        .filter(
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
        .scalar()
        or 0
    )


def _serialize_grant(
    grant: SupportAccessGrant,
    user: User | None = None,
    admin: PlatformAdmin | None = None,
    user_email: str | None = None,
    user_name: str | None = None,
    admin_name: str | None = None,
    admin_email: str | None = None,
) -> dict:
    now = now_utc()
    active = grant.revoked_at is None and grant.expires_at > now
    if active:
        state = "active"
    elif grant.revoked_at is not None:
        state = "revoked"
    else:
        state = "expired"
    return {
        "id": grant.id,
        "user_id": grant.user_id,
        "user_email": user.email if user is not None else user_email,
        "user_name": user.full_name if user is not None else user_name,
        "admin_id": grant.admin_id,
        "admin_name": admin.full_name if admin is not None else admin_name,
        "admin_email": admin.email if admin is not None else admin_email,
        "reason": grant.reason,
        "expires_at": iso(grant.expires_at),
        "revoked_at": iso(grant.revoked_at),
        "revoked_by": grant.revoked_by,
        "access_count": int(grant.access_count or 0),
        "last_accessed_at": iso(grant.last_accessed_at),
        "created_at": iso(grant.created_at),
        "is_active": active,
        "state": state,
    }


def _try_status_email(user: User, title: str, message: str, platform_name: str) -> None:
    if not email_is_configured():
        return
    try:
        send_account_status_email(user.email, user.full_name, title, message, platform_name)
    except Exception:
        # Status change must succeed even if the notification email fails.
        pass


def _notify_user(db: Session, user_id: int, title: str, message: str, category: str = "account") -> None:
    db.add(
        UserNotification(
            user_id=user_id,
            title=title[:160],
            message=message,
            category=category,
            created_at=now_utc(),
        )
    )


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
@router.get("/dashboard")
def admin_dashboard(
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    now = now_utc()
    today = now.date()
    month_start = datetime(today.year, today.month, 1)
    next_month_start = datetime(
        (month_start + timedelta(days=32)).year, (month_start + timedelta(days=32)).month, 1
    )
    today_start = datetime(today.year, today.month, today.day)

    def _count_status(status: str) -> int:
        return db.query(func.count(User.id)).filter(User.account_status == status).scalar() or 0

    total = db.query(func.count(User.id)).scalar() or 0
    verified = db.query(func.count(User.id)).filter(User.email_verified.is_(True)).scalar() or 0
    active = _count_status("active")
    inactive = _count_status("inactive")
    suspended = _count_status("suspended")
    pending = _count_status("pending")
    new_this_month = (
        db.query(func.count(User.id))
        .filter(User.created_at >= month_start, User.created_at < next_month_start)
        .scalar()
        or 0
    )
    new_today = db.query(func.count(User.id)).filter(User.created_at >= today_start).scalar() or 0

    months = [month_label(f"{y}-{m:02d}") for y, m in _last_12_months(now.date())]
    month_keys = [f"{y}-{m:02d}" for y, m in _last_12_months(now.date())]
    first_month_start = datetime.strptime(month_keys[0] + "-01", "%Y-%m-%d")

    created_rows = (
        db.query(func.date_format(User.created_at, "%Y-%m"), func.count(User.id))
        .filter(User.created_at >= first_month_start)
        .group_by(func.date_format(User.created_at, "%Y-%m"))
        .all()
    )
    created_map = {str(k): int(v) for k, v in created_rows}

    active_rows = (
        db.query(func.date_format(AuditLog.created_at, "%Y-%m"), func.count(func.distinct(AuditLog.user_id)))
        .filter(AuditLog.action == "login.success", AuditLog.created_at >= first_month_start)
        .group_by(func.date_format(AuditLog.created_at, "%Y-%m"))
        .all()
    )
    active_map = {str(k): int(v) for k, v in active_rows}

    daily_rows = (
        db.query(func.date(User.created_at), func.count(User.id))
        .filter(User.created_at >= today_start - timedelta(days=13))
        .group_by(func.date(User.created_at))
        .all()
    )
    daily_map = {str(k): int(v) for k, v in daily_rows}
    daily = []
    for offset in range(13, -1, -1):
        d = today - timedelta(days=offset)
        daily.append({"date": d.isoformat(), "label": d.strftime("%d %b"), "count": daily_map.get(d.isoformat(), 0)})

    recent = db.query(User).order_by(User.created_at.desc(), User.id.desc()).limit(8).all()

    return {
        "generated_at": iso(now),
        "cards": {
            "total_users": total,
            "active_users": active,
            "inactive_users": inactive,
            "suspended_users": suspended,
            "pending_users": pending,
            "verified_users": verified,
            "unverified_users": total - verified,
            "new_this_month": new_this_month,
            "new_today": new_today,
        },
        "recent_registrations": [_admin_user_row(u) for u in recent],
        "charts": {
            "registration_growth": [
                {"month": key, "label": month_label(key), "count": created_map.get(key, 0)}
                for key in month_keys
            ],
            "monthly_active_users": [
                {"month": key, "label": month_label(key), "count": active_map.get(key, 0)}
                for key in month_keys
            ],
            "daily_registrations": daily,
            "status_breakdown": [
                {"status": "active", "label": "Active", "count": active},
                {"status": "inactive", "label": "Inactive", "count": inactive},
                {"status": "suspended", "label": "Suspended", "count": suspended},
                {"status": "pending", "label": "Pending verification", "count": pending},
            ],
            "verification_breakdown": [
                {"status": "verified", "label": "Verified", "count": verified},
                {"status": "unverified", "label": "Unverified", "count": total - verified},
            ],
        },
        "totals": {
            "active_users": active,
            "inactive_users": inactive,
            "suspended_users": suspended,
            "pending_users": pending,
            "verified_users": verified,
            "unverified_users": total - verified,
            "total_users": total,
        },
    }


def _last_12_months(today: date) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    y, m = today.year, today.month
    for _ in range(12):
        out.append((y, m))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    return list(reversed(out))


# ---------------------------------------------------------------------------
# User management
# ---------------------------------------------------------------------------
@router.get("/users")
def admin_list_users(
    search: str | None = Query(default=None, max_length=160),
    status: str | None = Query(default=None),
    verified: bool | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    query = db.query(User)
    if search and search.strip():
        like = f"%{search.strip()}%"
        query = query.filter(or_(User.full_name.ilike(like), User.email.ilike(like)))
    if status:
        if status not in STATUS_VALUES:
            raise HTTPException(status_code=400, detail="Invalid status filter.")
        query = query.filter(User.account_status == status)
    if verified is not None:
        query = query.filter(User.email_verified.is_(bool(verified)))
    if date_from is not None:
        query = query.filter(User.created_at >= datetime.combine(date_from, time.min))
    if date_to is not None:
        query = query.filter(User.created_at < datetime.combine(date_to + timedelta(days=1), time.min))

    total = query.count()
    rows = (
        query.order_by(User.created_at.desc(), User.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "items": [_admin_user_row(u) for u in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, (total + page_size - 1) // page_size),
    }


@router.get("/users/{user_id}")
def admin_user_detail(
    user_id: int,
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    user = _get_user_or_404(db, user_id)
    uid = user.id
    now = now_utc()

    def _count(model, *conditions) -> int:
        q = db.query(func.count(model.id)).filter(getattr(model, "user_id") == uid)
        for cond in conditions:
            q = q.filter(cond)
        return q.scalar() or 0

    # Account-level counts only. No amounts, merchants, notes or any household data.
    counts = {
        "active_sessions": _active_session_count(db, uid),
        "income_records": _count(Income, Income.deleted_at.is_(None)),
        "fixed_expenses": _count(Expense, Expense.deleted_at.is_(None), Expense.expense_type == "fixed"),
        "daily_expenses": _count(Expense, Expense.deleted_at.is_(None), Expense.expense_type == "daily"),
        "expense_payments": _count(ExpensePayment),
        "borrowings": _count(Loan, Loan.deleted_at.is_(None), Loan.loan_type == "borrowed"),
        "lending": _count(Loan, Loan.deleted_at.is_(None), Loan.loan_type == "lent"),
        "loan_transactions": _count(LoanTransaction),
        "income_categories": _count(IncomeCategory),
        "expense_categories": _count(ExpenseCategory),
        "recurring_templates": _count(RecurringExpenseTemplate),
    }

    login_count = (
        db.query(func.count(AuditLog.id))
        .filter(AuditLog.user_id == uid, AuditLog.action == "login.success")
        .scalar()
        or 0
    )
    failed_login_count = (
        db.query(func.count(AuditLog.id))
        .filter(AuditLog.user_id == uid, AuditLog.action.in_(["login.failed", "login.locked"]))
        .scalar()
        or 0
    )
    recent_actions = (
        db.query(AuditLog)
        .filter(AuditLog.user_id == uid)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(6)
        .all()
    )

    us = get_user_settings(db, uid)
    grants = (
        db.query(SupportAccessGrant)
        .filter(
            SupportAccessGrant.user_id == uid,
            SupportAccessGrant.revoked_at.is_(None),
            SupportAccessGrant.expires_at > now,
        )
        .order_by(SupportAccessGrant.created_at.desc())
        .all()
    )

    return {
        **_admin_user_row(user),
        "locked_until": iso(user.locked_until),
        "terms_accepted_at": iso(user.terms_accepted_at),
        "has_pending_email_change": bool(user.pending_email),
        "counts": counts,
        "activity_summary": {
            "login_count": login_count,
            "failed_login_count": failed_login_count,
            "last_login_at": iso(user.last_login_at),
            "recent_actions": [
                {
                    "action": a.action,
                    "entity_type": a.entity_type,
                    "created_at": iso(a.created_at),
                }
                for a in recent_actions
            ],
        },
        "support_access": {
            "consent_enabled": bool(us.get("support_access_consent", False)),
            "active_grants": [
                _serialize_grant(g, user=user, admin=db.query(PlatformAdmin).filter(PlatformAdmin.id == g.admin_id).first())
                for g in grants
            ],
        },
    }


@router.post("/users/{user_id}/activate")
def admin_activate_user(
    user_id: int,
    request: Request,
    payload: AdminUserActionRequest | None = Body(default=None),
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    user = _get_user_or_404(db, user_id)
    if user.account_status == "active":
        raise HTTPException(status_code=400, detail="This account is already active.")
    now = now_utc()
    user.account_status = "active"
    user.is_active = True
    user.email_verified = True
    user.failed_login_attempts = 0
    user.locked_until = None
    user.updated_at = now
    platform_name = get_platform_settings(db)["platform_name"]
    log_audit(db, user.id, "account.activated", "user", user.id, details="Account activated by a platform administrator.")
    log_platform_audit(
        db, auth.admin, "admin.user.activated", target_user=user,
        details=(payload.reason if payload and payload.reason else None), ip_address=client_ip(request),
    )
    _notify_user(
        db, user.id, "Account activated",
        f"Your {platform_name} account was activated. You can sign in now.",
    )
    db.commit()
    _try_status_email(user, "Your account was activated", "Your account has been activated. You can sign in now.", platform_name)
    return {"message": "User activated.", "user": _admin_user_row(user)}


@router.post("/users/{user_id}/deactivate")
def admin_deactivate_user(
    user_id: int,
    request: Request,
    payload: AdminUserActionRequest | None = Body(default=None),
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    user = _get_user_or_404(db, user_id)
    if user.account_status == "inactive":
        raise HTTPException(status_code=400, detail="This account is already inactive.")
    user.account_status = "inactive"
    user.is_active = False
    user.updated_at = now_utc()
    revoke_user_sessions(db, user.id)
    platform_name = get_platform_settings(db)["platform_name"]
    reason = payload.reason if payload and payload.reason else None
    log_audit(
        db, user.id, "account.deactivated", "user", user.id,
        details="Account deactivated by a platform administrator." + (f" Reason: {reason}" if reason else ""),
    )
    log_platform_audit(
        db, auth.admin, "admin.user.deactivated", target_user=user, details=reason,
        ip_address=client_ip(request),
    )
    _notify_user(
        db, user.id, "Account deactivated",
        f"Your {platform_name} account was deactivated by a platform administrator and all sessions were signed out.",
    )
    db.commit()
    _try_status_email(
        user, "Your account was deactivated",
        "Your account has been deactivated and signed out. Please contact platform support if you believe this is a mistake.",
        platform_name,
    )
    return {"message": "User deactivated and signed out of all sessions.", "user": _admin_user_row(user)}


@router.post("/users/{user_id}/suspend")
def admin_suspend_user(
    user_id: int,
    request: Request,
    payload: AdminUserActionRequest | None = Body(default=None),
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    user = _get_user_or_404(db, user_id)
    if user.account_status == "suspended":
        raise HTTPException(status_code=400, detail="This account is already suspended.")
    reason = payload.reason if payload and payload.reason else None
    if not reason:
        raise HTTPException(status_code=400, detail="A reason is required to suspend an account.")
    user.account_status = "suspended"
    user.is_active = False
    user.updated_at = now_utc()
    revoked = revoke_user_sessions(db, user.id)
    platform_name = get_platform_settings(db)["platform_name"]
    log_audit(
        db, user.id, "account.suspended", "user", user.id,
        details="Account suspended by a platform administrator." + (f" Reason: {reason}" if reason else ""),
    )
    log_platform_audit(
        db, auth.admin, "admin.user.suspended", target_user=user, details=reason,
        ip_address=client_ip(request),
    )
    _notify_user(
        db, user.id, "Account suspended",
        f"Your {platform_name} account was suspended and all active sessions were revoked."
        + (f" Reason: {reason}" if reason else ""),
    )
    db.commit()
    _try_status_email(
        user, "Your account was suspended",
        "Your account has been suspended and all sessions were revoked."
        + (f" Reason: {reason}" if reason else "")
        + " Please contact platform support.",
        platform_name,
    )
    return {
        "message": f"User suspended and {revoked} active session(s) revoked.",
        "user": _admin_user_row(user),
    }


@router.post("/users/{user_id}/reactivate")
def admin_reactivate_user(
    user_id: int,
    request: Request,
    payload: AdminUserActionRequest | None = Body(default=None),
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    user = _get_user_or_404(db, user_id)
    if user.account_status == "active":
        raise HTTPException(status_code=400, detail="This account is already active.")
    policy = get_platform_settings(db)
    platform_name = policy["platform_name"]
    reason = payload.reason if payload and payload.reason else None
    user.failed_login_attempts = 0
    user.locked_until = None
    requires_verification = bool(policy.get("require_email_verification", True)) and not user.email_verified
    if requires_verification:
        user.account_status = "pending"
        user.is_active = False
        message = (
            "Account returned to pending status. The user must verify their email address before signing in."
        )
    else:
        user.account_status = "active"
        user.is_active = True
        message = "User account reactivated. The user can sign in again."
    user.updated_at = now_utc()
    log_audit(
        db, user.id, "account.reactivated", "user", user.id,
        details="Account reactivated by a platform administrator." + (f" Reason: {reason}" if reason else ""),
    )
    log_platform_audit(
        db, auth.admin, "admin.user.reactivated", target_user=user, details=reason,
        ip_address=client_ip(request),
    )
    _notify_user(
        db, user.id, "Account reactivated",
        message if not requires_verification else "Your account was returned to pending verification. Please verify your email address to sign in.",
    )
    db.commit()
    _try_status_email(user, "Your account was reactivated", message, platform_name)
    return {"message": message, "user": _admin_user_row(user)}


@router.post("/users/{user_id}/reset-access")
def admin_reset_user_access(
    user_id: int,
    request: Request,
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    user = _get_user_or_404(db, user_id)
    if not email_is_configured():
        raise HTTPException(status_code=503, detail=EMAIL_SETUP_ERROR)
    check_rate_limit(f"admin-reset-access:{auth.admin.id}", 20, 3600)
    now = now_utc()
    revoked = revoke_user_sessions(db, user.id)
    user.failed_login_attempts = 0
    user.locked_until = None
    user.updated_at = now

    # Invalidate any previous unused reset links for this account.
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None)
    ).update({PasswordResetToken.used_at: now}, synchronize_session=False)

    raw_token = generate_token(32)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=now + timedelta(minutes=30),
            created_at=now,
        )
    )
    link = f"{settings.FRONTEND_URL.rstrip('/')}/auth/reset-password?token={quote(raw_token)}"
    platform_name = get_platform_settings(db)["platform_name"]
    try:
        result = send_password_reset_email(user.email, user.full_name, link, platform_name)
    except EmailNotConfigured:
        db.rollback()
        raise HTTPException(status_code=503, detail=EMAIL_SETUP_ERROR)
    except EmailDeliveryError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="The password reset email could not be delivered right now. Please try again later.",
        )

    log_audit(
        db, user.id, "account.access_reset", "user", user.id,
        details="A platform administrator sent a password reset link and signed out all sessions.",
    )
    log_platform_audit(
        db, auth.admin, "admin.user.reset_access", target_user=user,
        details="Password reset link issued; all user sessions revoked and any account lockout cleared.",
        ip_address=client_ip(request),
    )
    _notify_user(
        db, user.id, "Password reset requested by administrator",
        f"A platform administrator sent you a password reset link. All existing sessions were signed out.",
        category="security",
    )
    db.commit()

    response = {
        "message": f"A password reset link was sent to {user.email}. All active sessions were signed out and any lockout was cleared.",
        "email_sent": True,
        "sessions_revoked": revoked,
    }
    if settings.is_dev and result and result.get("transport") == "outbox":
        response["dev_reset_url"] = link
    return response


@router.delete("/users/{user_id}")
def admin_delete_user(
    user_id: int,
    payload: AdminDeleteUserRequest,
    request: Request,
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    user = _get_user_or_404(db, user_id)
    if str(payload.confirm_email).strip().lower() != user.email.lower():
        raise HTTPException(
            status_code=400,
            detail="The confirmation email does not match this user's email address.",
        )
    if user.account_status in ("active", "pending"):
        raise HTTPException(
            status_code=409,
            detail="Deactivate or suspend the account before permanently deleting it.",
        )

    uid = user.id
    target_email = user.email
    target_name = user.full_name
    reason = payload.reason
    counts = {
        "income_records": db.query(func.count(Income.id)).filter(Income.user_id == uid).scalar() or 0,
        "fixed_bills": db.query(func.count(Expense.id))
        .filter(Expense.user_id == uid, Expense.expense_type == "fixed")
        .scalar()
        or 0,
        "daily_expenses": db.query(func.count(Expense.id))
        .filter(Expense.user_id == uid, Expense.expense_type == "daily")
        .scalar()
        or 0,
        "payments": db.query(func.count(ExpensePayment.id)).filter(ExpensePayment.user_id == uid).scalar() or 0,
        "loans": db.query(func.count(Loan.id)).filter(Loan.user_id == uid).scalar() or 0,
        "loan_transactions": db.query(func.count(LoanTransaction.id))
        .filter(LoanTransaction.user_id == uid)
        .scalar()
        or 0,
    }

    # Delete every tenant-owned row explicitly, then the account itself.
    for model in (
        SupportAccessGrant,
        UserNotification,
        AuditLog,
        UserSetting,
        EmailVerificationToken,
        PasswordResetToken,
        UserSession,
        LoanTransaction,
        Loan,
        ExpensePayment,
        Expense,
        RecurringExpenseTemplate,
        Income,
        IncomeCategory,
        ExpenseCategory,
    ):
        db.query(model).filter(model.user_id == uid).delete(synchronize_session=False)
    db.flush()
    # Also drop any admin audit rows pointing at the deleted account? Keep platform
    # audit history (target_user_id is not a foreign key) for accountability.
    db.query(User).filter(User.id == uid).delete(synchronize_session=False)
    log_platform_audit(
        db, auth.admin, "admin.user.deleted", target_user_id=uid, target_email=target_email,
        details=(
            f"Account '{target_name}' permanently deleted after being deactivated/suspended. "
            f"Removed records: {counts}."
            + (f" Reason: {reason}" if reason else "")
        ),
        ip_address=client_ip(request),
    )
    db.commit()

    # Best-effort removal of this user's private backup directory.
    try:
        shutil.rmtree(str(settings.BACKUP_DIR) + f"/user_{uid}", ignore_errors=True)
    except Exception:
        pass

    return {"message": f"User {target_email} and all associated data were permanently deleted.", "user_id": uid, "counts": counts}


@router.get("/users/{user_id}/activity")
def admin_user_activity(
    user_id: int,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    user = _get_user_or_404(db, user_id)
    query = db.query(AuditLog).filter(AuditLog.user_id == user.id)
    total = query.count()
    rows = (
        query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    now = now_utc()
    sessions = (
        db.query(UserSession)
        .filter(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
        .order_by(UserSession.created_at.desc())
        .all()
    )
    return {
        "user_id": user.id,
        "items": [
            {
                "id": a.id,
                "action": a.action,
                "entity_type": a.entity_type,
                "created_at": iso(a.created_at),
            }
            for a in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, (total + page_size - 1) // page_size),
        "active_sessions": [
            {
                "id": s.id,
                "created_at": iso(s.created_at),
                "last_seen_at": iso(s.last_seen_at),
                "expires_at": iso(s.expires_at),
                "remember_me": bool(s.remember_me),
                "ip_address": s.ip_address,
                "user_agent": s.user_agent,
            }
            for s in sessions
        ],
    }


# ---------------------------------------------------------------------------
# Platform settings
# ---------------------------------------------------------------------------
def _settings_payload(db: Session) -> dict:
    policy = get_platform_settings(db)
    return {
        **policy,
        "meta": {
            "email_configured": email_is_configured(),
            "email_transport": email_transport(),
            "environment": settings.APP_ENV,
            "is_production": settings.is_production,
            "is_dev": settings.is_dev,
            "frontend_url": settings.FRONTEND_URL,
        },
    }


@router.get("/settings")
def admin_get_settings(
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    return _settings_payload(db)


@router.put("/settings")
def admin_update_settings(
    payload: PlatformSettingsUpdate,
    request: Request,
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    before = get_platform_settings(db)
    updates = payload.model_dump(exclude_unset=True)
    # Optional text fields sent empty are stored as empty strings.
    for key in ("platform_logo_url", "announcement"):
        if key in updates and updates[key] is None:
            updates[key] = ""
    if "platform_name" in updates and updates["platform_name"] is None:
        updates.pop("platform_name")
    if not updates:
        raise HTTPException(status_code=400, detail="No settings were provided to update.")
    if (
        updates.get("remember_me_days") is not None
        and updates.get("remember_me_idle_days") is not None
        and updates["remember_me_idle_days"] > updates["remember_me_days"]
    ):
        raise HTTPException(status_code=422, detail="Remember-me idle days cannot exceed the remember-me session length.")
    if (
        "remember_me_days" in updates
        and updates["remember_me_days"] is not None
        and updates["remember_me_days"] < before.get("remember_me_idle_days", 7)
        and "remember_me_idle_days" not in updates
    ):
        raise HTTPException(status_code=422, detail="Remember-me days cannot be less than the current remember-me idle days.")

    set_platform_settings(db, updates)
    changed = {k: {"old": before.get(k), "new": v} for k, v in updates.items() if before.get(k) != v}
    if changed:
        log_platform_audit(
            db, auth.admin, "admin.settings.updated",
            details="Updated platform settings: " + ", ".join(sorted(changed.keys())),
            ip_address=client_ip(request),
        )
        db.commit()
    return _settings_payload(db)


# ---------------------------------------------------------------------------
# Platform reports (user statistics only)
# ---------------------------------------------------------------------------
def _build_platform_report(db: Session, year: int) -> dict:
    now = now_utc()
    today = now.date()
    year_start = datetime(year, 1, 1)
    year_end = datetime(year + 1, 1, 1)
    month_start = datetime(today.year, today.month, 1)
    next_month_start = datetime(
        (month_start + timedelta(days=32)).year, (month_start + timedelta(days=32)).month, 1
    )
    today_start = datetime(today.year, today.month, today.day)

    def _count_status(status: str) -> int:
        return db.query(func.count(User.id)).filter(User.account_status == status).scalar() or 0

    total = db.query(func.count(User.id)).scalar() or 0
    verified = db.query(func.count(User.id)).filter(User.email_verified.is_(True)).scalar() or 0

    created_rows = (
        db.query(func.date_format(User.created_at, "%Y-%m"), func.count(User.id))
        .filter(User.created_at >= year_start, User.created_at < year_end)
        .group_by(func.date_format(User.created_at, "%Y-%m"))
        .all()
    )
    created_map = {str(k): int(v) for k, v in created_rows}

    verified_rows = (
        db.query(func.date_format(AuditLog.created_at, "%Y-%m"), func.count(func.distinct(AuditLog.user_id)))
        .filter(
            AuditLog.action == "email.verified",
            AuditLog.created_at >= year_start,
            AuditLog.created_at < year_end,
        )
        .group_by(func.date_format(AuditLog.created_at, "%Y-%m"))
        .all()
    )
    verified_map = {str(k): int(v) for k, v in verified_rows}

    active_rows = (
        db.query(func.date_format(AuditLog.created_at, "%Y-%m"), func.count(func.distinct(AuditLog.user_id)))
        .filter(
            AuditLog.action == "login.success",
            AuditLog.created_at >= year_start,
            AuditLog.created_at < year_end,
        )
        .group_by(func.date_format(AuditLog.created_at, "%Y-%m"))
        .all()
    )
    active_map = {str(k): int(v) for k, v in active_rows}

    suspended_rows = (
        db.query(func.date_format(PlatformAuditLog.created_at, "%Y-%m"), func.count(PlatformAuditLog.id))
        .filter(
            PlatformAuditLog.action == "admin.user.suspended",
            PlatformAuditLog.created_at >= year_start,
            PlatformAuditLog.created_at < year_end,
        )
        .group_by(func.date_format(PlatformAuditLog.created_at, "%Y-%m"))
        .all()
    )
    suspended_map = {str(k): int(v) for k, v in suspended_rows}

    deleted_rows = (
        db.query(func.date_format(PlatformAuditLog.created_at, "%Y-%m"), func.count(PlatformAuditLog.id))
        .filter(
            PlatformAuditLog.action == "admin.user.deleted",
            PlatformAuditLog.created_at >= year_start,
            PlatformAuditLog.created_at < year_end,
        )
        .group_by(func.date_format(PlatformAuditLog.created_at, "%Y-%m"))
        .all()
    )
    deleted_map = {str(k): int(v) for k, v in deleted_rows}

    months = []
    for m in range(1, 13):
        key = f"{year}-{m:02d}"
        months.append(
            {
                "month": key,
                "label": month_label(key),
                "new_users": created_map.get(key, 0),
                "verified_users": verified_map.get(key, 0),
                "active_users": active_map.get(key, 0),
                "suspended_accounts": suspended_map.get(key, 0),
                "deleted_accounts": deleted_map.get(key, 0),
            }
        )

    return {
        "year": year,
        "generated_at": iso(now),
        "privacy_note": "User statistics only. Household financial records are never included.",
        "summary": {
            "total_users": total,
            "active_users": _count_status("active"),
            "inactive_users": _count_status("inactive"),
            "suspended_users": _count_status("suspended"),
            "pending_users": _count_status("pending"),
            "verified_users": verified,
            "unverified_users": total - verified,
            "new_this_year": db.query(func.count(User.id))
            .filter(User.created_at >= year_start, User.created_at < year_end)
            .scalar()
            or 0,
            "new_this_month": db.query(func.count(User.id))
            .filter(User.created_at >= month_start, User.created_at < next_month_start)
            .scalar()
            or 0,
            "new_today": db.query(func.count(User.id)).filter(User.created_at >= today_start).scalar() or 0,
            "suspensions_this_year": db.query(func.count(PlatformAuditLog.id))
            .filter(
                PlatformAuditLog.action == "admin.user.suspended",
                PlatformAuditLog.created_at >= year_start,
                PlatformAuditLog.created_at < year_end,
            )
            .scalar()
            or 0,
        },
        "months": months,
        "status_breakdown": {
            "active": _count_status("active"),
            "inactive": _count_status("inactive"),
            "suspended": _count_status("suspended"),
            "pending": _count_status("pending"),
        },
    }


@router.get("/reports")
def admin_platform_report(
    year: int | None = Query(default=None, ge=2000, le=2100),
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    year = year or now_utc().year
    return _build_platform_report(db, year)


@router.get("/reports/export")
def admin_platform_report_export(
    format: str = Query(default="pdf"),
    year: int | None = Query(default=None, ge=2000, le=2100),
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    fmt = (format or "").lower()
    if fmt not in ("pdf", "xlsx", "csv"):
        raise HTTPException(status_code=400, detail="Unsupported export format. Use pdf, xlsx or csv.")
    year = year or now_utc().year
    report = _build_platform_report(db, year)
    content, media_type, filename = export_platform_report(report, fmt)
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


# ---------------------------------------------------------------------------
# Platform audit logs
# ---------------------------------------------------------------------------
@router.get("/audit-logs")
def admin_audit_logs(
    search: str | None = Query(default=None, max_length=160),
    action: str | None = Query(default=None, max_length=80),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    query = db.query(PlatformAuditLog)
    if search and search.strip():
        like = f"%{search.strip()}%"
        query = query.filter(
            or_(
                PlatformAuditLog.action.ilike(like),
                PlatformAuditLog.admin_email.ilike(like),
                PlatformAuditLog.target_email.ilike(like),
                PlatformAuditLog.details.ilike(like),
            )
        )
    if action:
        query = query.filter(PlatformAuditLog.action == action)
    total = query.count()
    rows = (
        query.order_by(PlatformAuditLog.created_at.desc(), PlatformAuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    admin_ids = {r.admin_id for r in rows if r.admin_id is not None}
    admins = (
        {a.id: a for a in db.query(PlatformAdmin).filter(PlatformAdmin.id.in_(admin_ids)).all()}
        if admin_ids
        else {}
    )
    action_rows = db.query(PlatformAuditLog.action).distinct().order_by(PlatformAuditLog.action).all()
    return {
        "items": [
            {
                "id": r.id,
                "admin_id": r.admin_id,
                "admin_name": admins[r.admin_id].full_name if r.admin_id in admins else None,
                "admin_email": r.admin_email,
                "action": r.action,
                "target_user_id": r.target_user_id,
                "target_email": r.target_email,
                "details": r.details,
                "ip_address": r.ip_address,
                "created_at": iso(r.created_at),
            }
            for r in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, (total + page_size - 1) // page_size),
        "actions": [a for (a,) in action_rows],
    }


# ---------------------------------------------------------------------------
# Support access (exceptional, consented, time-limited, read-only, audited)
# ---------------------------------------------------------------------------
@router.get("/support-access")
def admin_list_support_grants(
    active_only: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    now = now_utc()
    query = (
        db.query(SupportAccessGrant, User, PlatformAdmin)
        .join(User, User.id == SupportAccessGrant.user_id)
        .join(PlatformAdmin, PlatformAdmin.id == SupportAccessGrant.admin_id)
    )
    if active_only:
        query = query.filter(
            SupportAccessGrant.revoked_at.is_(None), SupportAccessGrant.expires_at > now
        )
    total = query.count()
    rows = (
        query.order_by(SupportAccessGrant.created_at.desc(), SupportAccessGrant.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    active_count = (
        db.query(func.count(SupportAccessGrant.id))
        .filter(SupportAccessGrant.revoked_at.is_(None), SupportAccessGrant.expires_at > now)
        .scalar()
        or 0
    )
    return {
        "items": [_serialize_grant(g, user=u, admin=a) for g, u, a in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, (total + page_size - 1) // page_size),
        "active_count": active_count,
    }


@router.post("/support-access", status_code=201)
def admin_create_support_grant(
    payload: SupportAccessCreateRequest,
    request: Request,
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    policy = get_platform_settings(db)
    if not policy.get("support_access_enabled", True):
        raise HTTPException(
            status_code=403,
            detail="Support access is disabled in the platform settings.",
        )
    user = _get_user_or_404(db, payload.user_id)
    us = get_user_settings(db, user.id)
    if not us.get("support_access_consent", False):
        raise HTTPException(
            status_code=403,
            detail="This user has not enabled support-access consent. Support access cannot be opened without the account owner's explicit consent.",
        )
    now = now_utc()
    existing = (
        db.query(SupportAccessGrant)
        .filter(
            SupportAccessGrant.user_id == user.id,
            SupportAccessGrant.revoked_at.is_(None),
            SupportAccessGrant.expires_at > now,
        )
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail="An active support-access grant already exists for this user. Revoke it before opening a new one.",
        )
    check_rate_limit(f"support-grant-create:{auth.admin.id}", 30, 3600)
    grant = SupportAccessGrant(
        admin_id=auth.admin.id,
        user_id=user.id,
        reason=payload.reason,
        expires_at=now + timedelta(minutes=int(payload.duration_minutes)),
        created_at=now,
    )
    db.add(grant)
    db.flush()
    expires_text = grant.expires_at.strftime("%Y-%m-%d %H:%M")
    log_platform_audit(
        db, auth.admin, "support_access.granted", target_user=user,
        details=f"Read-only support access granted for {payload.duration_minutes} minutes until {expires_text} UTC. Reason: {payload.reason}",
        ip_address=client_ip(request),
    )
    log_audit(
        db, user.id, "support_access.granted", "support_access", grant.id,
        details=f"Read-only support access opened by platform administrator {auth.admin.full_name} until {expires_text} UTC. Reason: {payload.reason}",
        ip_address=client_ip(request),
    )
    _notify_user(
        db, user.id, "Read-only support access opened",
        f"Platform administrator {auth.admin.full_name} opened a read-only support session on your workspace until {expires_text} UTC. "
        f"Reason given: {payload.reason}. You can revoke it or withdraw consent at any time in Settings > Privacy & support.",
        category="security",
    )
    db.commit()
    if email_is_configured():
        try:
            send_support_access_notice(
                user.email, user.full_name, auth.admin.full_name, payload.reason,
                expires_text, policy["platform_name"],
            )
        except Exception:
            pass
    return _serialize_grant(grant, user=user, admin=auth.admin)


@router.post("/support-access/{grant_id}/revoke")
def admin_revoke_support_grant(
    grant_id: int,
    request: Request,
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    grant = db.query(SupportAccessGrant).filter(SupportAccessGrant.id == grant_id).first()
    if grant is None:
        raise HTTPException(status_code=404, detail="Support-access grant not found.")
    now = now_utc()
    if grant.revoked_at is not None or grant.expires_at <= now:
        raise HTTPException(status_code=400, detail="This support-access grant is no longer active.")
    user = db.query(User).filter(User.id == grant.user_id).first()
    grant.revoked_at = now
    grant.revoked_by = "admin"
    log_platform_audit(
        db, auth.admin, "support_access.revoked",
        target_user=user, target_user_id=grant.user_id,
        target_email=user.email if user else None,
        details=f"Support-access grant #{grant.id} revoked by administrator.", ip_address=client_ip(request),
    )
    if user is not None:
        log_audit(
            db, user.id, "support_access.revoked", "support_access", grant.id,
            details="Support access was revoked by a platform administrator.", ip_address=client_ip(request),
        )
    db.commit()
    return _serialize_grant(grant, user=user, admin=auth.admin)


@router.get("/support-access/{grant_id}/workspace")
def admin_support_workspace(
    grant_id: int,
    request: Request,
    month: str | None = Query(default=None),
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    grant = db.query(SupportAccessGrant).filter(SupportAccessGrant.id == grant_id).first()
    if grant is None:
        raise HTTPException(status_code=404, detail="Support-access grant not found.")
    now = now_utc()
    if grant.revoked_at is not None or grant.expires_at <= now:
        raise HTTPException(
            status_code=403,
            detail="This support-access grant has expired or has been revoked.",
        )
    if grant.admin_id != auth.admin.id:
        raise HTTPException(
            status_code=403,
            detail="Only the administrator who opened this support-access grant can use it.",
        )
    policy = get_platform_settings(db)
    if not policy.get("support_access_enabled", True):
        raise HTTPException(status_code=403, detail="Support access is disabled in the platform settings.")
    user = db.query(User).filter(User.id == grant.user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    us = get_user_settings(db, user.id)
    if not us.get("support_access_consent", False):
        raise HTTPException(
            status_code=403,
            detail="The account owner has withdrawn support-access consent. Access is no longer available.",
        )

    us_tz = us.get("timezone")
    month = month or current_month(us_tz)
    try:
        month_bounds(month)
    except ValueError:
        raise HTTPException(status_code=400, detail="Month must be in YYYY-MM format.")

    check_rate_limit(f"support-workspace:{grant.id}", 120, 3600)
    grant.access_count = int(grant.access_count or 0) + 1
    grant.last_accessed_at = now
    log_platform_audit(
        db, auth.admin, "support_access.viewed", target_user=user,
        details=f"Viewed read-only workspace snapshot for {month} under grant #{grant.id} (view #{grant.access_count}).",
        ip_address=client_ip(request),
    )
    log_audit(
        db, user.id, "support_access.viewed", "support_access", grant.id,
        details=f"Platform administrator {auth.admin.full_name} viewed a read-only snapshot of {month} under grant #{grant.id}.",
        ip_address=client_ip(request),
    )
    db.commit()

    report = build_monthly_report(db, user, month, us)
    dashboard = build_dashboard(db, user.id, month, us)
    return {
        "grant": _serialize_grant(grant, user=user, admin=auth.admin),
        "read_only": True,
        "notice": "Read-only view. You cannot edit, delete or export anything from this screen.",
        "settings": {
            "household_name": us.get("household_name"),
            "currency": us.get("currency"),
            "timezone": us.get("timezone"),
            "date_format": us.get("date_format"),
        },
        "dashboard": json_safe(dashboard),
        "report": json_safe(report),
    }


# ---------------------------------------------------------------------------
# Platform backups
# ---------------------------------------------------------------------------
@router.get("/backups")
def admin_list_backups(auth: AdminAuthContext = Depends(get_admin_auth)):
    items = list_platform_backups()
    return {"items": items, "total": len(items)}


@router.post("/backups", status_code=201)
def admin_create_backup(
    request: Request,
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    check_rate_limit(f"platform-backup-create:{auth.admin.id}", 10, 3600)
    meta = create_platform_backup(db)
    log_platform_audit(
        db, auth.admin, "backup.created",
        details=f"Created encrypted platform backup {meta['filename']}", ip_address=client_ip(request),
    )
    db.commit()
    return meta


@router.get("/backups/{filename}/download")
def admin_download_backup(
    filename: str,
    auth: AdminAuthContext = Depends(get_admin_auth),
):
    try:
        content = read_platform_backup_file(filename)
    except BackupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/backups/restore")
def admin_restore_backup(
    payload: AdminBackupRestoreRequest,
    request: Request,
    response: Response,
    auth: AdminAuthContext = Depends(get_admin_auth),
    db: Session = Depends(get_db),
):
    check_rate_limit(f"platform-backup-restore:{auth.admin.id}", 10, 3600)
    actor_id = auth.admin.id
    actor_email = auth.admin.email
    actor_name = auth.admin.full_name
    try:
        result = restore_platform_backup(db, payload.filename)
    except BackupError as exc:
        db.rollback()
        message = str(exc)
        status_code = 404 if "not found" in message.lower() else 400
        raise HTTPException(status_code=status_code, detail=message)

    # Session: all admin and user sessions were wiped by the restore.
    restored_admin = db.query(PlatformAdmin).filter(PlatformAdmin.id == actor_id).first()
    log_platform_audit(
        db, restored_admin, "backup.restored",
        admin_email=actor_email,
        details=(
            f"Platform backup {payload.filename} restored by {actor_name} ({actor_email}). "
            "All sessions were revoked and password hashes were replaced with the backup content."
        ),
        ip_address=client_ip(request),
    )
    db.commit()
    clear_admin_cookies(response)
    clear_user_cookies(response)
    return {
        "message": "Platform backup restored. All active sessions were signed out; please sign in again with the administrator credentials from the restored backup.",
        "requires_relogin": True,
        **result,
    }
