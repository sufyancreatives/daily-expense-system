"""Authentication, session, lockout and permission tests."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.errors import (
    AccountLockedError,
    AuthenticationError,
    ConflictError,
    PermissionDeniedError,
    ValidationError,
)
from conftest import (
    ACCOUNTANT_PASSWORD,
    ADMIN_PASSWORD,
    VIEWER_PASSWORD,
    add_income,
    income_category_id,
    make_user,
    switch_login,
)
from app.utils.date_helpers import Period


# --------------------------------------------------------------------- setup
def test_first_launch_requires_admin_setup(ctx):
    assert ctx.auth.needs_setup() is True
    with pytest.raises(AuthenticationError):
        ctx.auth.login("admin", ADMIN_PASSWORD)

    user_id = ctx.auth.create_initial_admin("  Admin ", ADMIN_PASSWORD, ADMIN_PASSWORD)
    assert user_id > 0
    assert ctx.auth.needs_setup() is False

    with pytest.raises(ConflictError):
        ctx.auth.create_initial_admin("second", "Another#Pass2026", "Another#Pass2026")


def test_password_is_stored_only_as_argon2id_hash(ctx):
    ctx.auth.create_initial_admin("admin", ADMIN_PASSWORD, ADMIN_PASSWORD)
    user = ctx.repos["users"].get_by_username("admin")
    assert user is not None
    assert user.username == "admin"
    assert user.password_hash != ADMIN_PASSWORD
    assert ADMIN_PASSWORD not in user.password_hash
    assert user.password_hash.startswith("$argon2id$")
    assert ctx.hasher.verify(user.password_hash, ADMIN_PASSWORD)
    assert not ctx.hasher.verify(user.password_hash, "wrong password")


def test_admin_creation_validates_username_and_strong_password(ctx):
    with pytest.raises(ValidationError):
        ctx.auth.create_initial_admin("ab", ADMIN_PASSWORD, ADMIN_PASSWORD)
    with pytest.raises(ValidationError):
        ctx.auth.create_initial_admin("admin", "short", "short")
    with pytest.raises(ValidationError):
        ctx.auth.create_initial_admin("admin", "shortpass", "shortpass")
    with pytest.raises(ValidationError):
        ctx.auth.create_initial_admin("admin", "alllowercase", "alllowercase")
    with pytest.raises(ValidationError):
        ctx.auth.create_initial_admin("admin", ADMIN_PASSWORD, "Different#Pass2026")
    with pytest.raises(ValidationError):
        ctx.auth.create_initial_admin("admin", "Admin#Pass2026", "Admin#Pass2026")
    # Long passphrases are accepted
    assert ctx.auth.create_initial_admin("admin", "a long passphrase with spaces 2026", "a long passphrase with spaces 2026")


# --------------------------------------------------------------------- login
def test_login_success_failure_and_audit(admin_ctx):
    ctx = admin_ctx
    wrong_password = "Wrong#Pass9999"
    ctx.auth.logout()
    assert ctx.auth.current_user is None

    with pytest.raises(AuthenticationError) as wrong:
        ctx.auth.login("admin", wrong_password)
    assert str(wrong.value) == "Invalid username or password."

    with pytest.raises(AuthenticationError) as unknown:
        ctx.auth.login("nobody", wrong_password)
    assert str(unknown.value) == "Invalid username or password."

    user = ctx.auth.login("ADMIN", ADMIN_PASSWORD)  # usernames are normalized
    assert user.username == "admin"
    assert user.role_name == "Admin"
    assert "users.manage" in user.permissions
    assert "backup.restore" in user.permissions
    assert ctx.auth.is_authenticated

    ctx.auth.logout()
    logs = ctx.repos["audit"].list(limit=100)
    actions = [log.action for log in logs]
    assert "auth.login_success" in actions
    assert actions.count("auth.login_failed") == 2
    assert "auth.logout" in actions
    # No password material is written to the audit log
    for log in logs:
        joined = f"{log.old_values} {log.new_values}"
        assert wrong_password not in joined
        assert ADMIN_PASSWORD not in joined


def test_failed_login_lockout_and_expiry(admin_ctx):
    ctx = admin_ctx
    ctx.auth.logout()
    max_attempts = ctx.settings.max_failed_logins()
    assert max_attempts == 5

    for _ in range(max_attempts - 1):
        with pytest.raises(AuthenticationError):
            ctx.auth.login("admin", "Wrong#Pass9999")
    with pytest.raises(AccountLockedError) as locked:
        ctx.auth.login("admin", "Wrong#Pass9999")
    assert "locked" in str(locked.value).lower()

    # Correct credentials are still rejected while the lock is active
    with pytest.raises(AccountLockedError):
        ctx.auth.login("admin", ADMIN_PASSWORD)

    user = ctx.repos["users"].get_by_username("admin")
    assert user.failed_login_attempts == max_attempts
    assert user.is_locked()
    assert any(log.action == "auth.account_locked" for log in ctx.repos["audit"].list(limit=50))

    # Simulate the lockout window expiring
    past = (datetime.now() - timedelta(minutes=1)).isoformat(timespec="seconds")
    ctx.repos["users"].update(user.id, locked_until=past)
    principal = ctx.auth.login("admin", ADMIN_PASSWORD)
    assert principal.username == "admin"
    refreshed = ctx.repos["users"].get_by_username("admin")
    assert refreshed.failed_login_attempts == 0
    assert refreshed.locked_until is None
    assert refreshed.last_login_at is not None


def test_inactive_user_cannot_login(admin_ctx):
    ctx = admin_ctx
    admin = ctx.auth.current_user
    make_user(ctx, admin, "accountant", "Accountant", ACCOUNTANT_PASSWORD)
    ctx.users.set_active(admin, ctx.repos["users"].get_by_username("accountant").id, False)

    with pytest.raises(AuthenticationError) as err:
        ctx.auth.login("accountant", ACCOUNTANT_PASSWORD)
    assert str(err.value) == "Invalid username or password."
    logs = [log for log in ctx.repos["audit"].list(limit=20) if log.action == "auth.login_failed"]
    assert any('"account_inactive"' in (log.new_values or "") for log in logs)


# ------------------------------------------------------------- sessions/lock
def test_session_timeout_locks_and_requires_password(admin_ctx):
    ctx = admin_ctx
    auth = ctx.auth
    assert auth.is_timed_out() is False  # 10 minute default

    # Two minutes later the 10 minute default has not expired yet
    assert auth.is_timed_out(datetime.now() + timedelta(minutes=2)) is False
    # Eleven minutes without activity is a timeout
    assert auth.is_timed_out(datetime.now() + timedelta(minutes=11)) is True

    ctx.settings.update_security(
        ctx.auth.current_user,
        password=ADMIN_PASSWORD,
        session_timeout_minutes=5,
        max_failed_logins=5,
        lockout_minutes=15,
        min_password_length=10,
        backup_reminder_days=7,
    )
    assert auth.is_timed_out(datetime.now() + timedelta(minutes=6)) is True

    auth.lock("inactivity")
    assert auth.is_locked
    assert auth.current_user is not None  # identity kept while locked
    assert auth.confirm_password(ADMIN_PASSWORD) is False  # locked sessions need unlock first

    with pytest.raises(AuthenticationError):
        auth.unlock("Wrong#Pass9999")
    assert auth.is_locked
    auth.unlock(ADMIN_PASSWORD)
    assert not auth.is_locked
    assert auth.is_timed_out() is False

    actions = [log.action for log in ctx.repos["audit"].list(limit=30)]
    assert "auth.session_locked" in actions
    assert "auth.session_unlocked" in actions
    assert "auth.unlock_failed" in actions
    assert "settings.security_updated" in actions


def test_security_settings_require_password_confirmation(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    with pytest.raises(AuthenticationError):
        ctx.settings.update_security(
            actor,
            password="Wrong#Pass9999",
            session_timeout_minutes=15,
            max_failed_logins=4,
            lockout_minutes=10,
            min_password_length=12,
            backup_reminder_days=3,
        )
    assert ctx.settings.session_timeout_minutes() == 10
    with pytest.raises(ValidationError):
        ctx.settings.update_security(
            actor,
            password=ADMIN_PASSWORD,
            session_timeout_minutes=0,
            max_failed_logins=4,
            lockout_minutes=10,
            min_password_length=12,
            backup_reminder_days=3,
        )
    updated = ctx.settings.update_security(
        actor,
        password=ADMIN_PASSWORD,
        session_timeout_minutes=15,
        max_failed_logins=4,
        lockout_minutes=10,
        min_password_length=12,
        backup_reminder_days=3,
    )
    assert updated["session_timeout_minutes"] == 15
    assert ctx.settings.max_failed_logins() == 4


def test_logout_clears_session_and_revokes_token(admin_ctx):
    ctx = admin_ctx
    token = ctx.auth.session_token
    ctx.auth.logout()
    assert ctx.auth.current_user is None
    assert ctx.auth.session_token is None
    session = ctx.repos["users"].get_session_by_token(token)
    assert session.revoked_at is not None
    assert session.revoked_reason == "logout"


def test_password_change_invalidates_old_password_and_existing_sessions(admin_ctx):
    ctx = admin_ctx
    auth = ctx.auth
    user = ctx.repos["users"].get_by_username("admin")
    old_token = auth.session_token
    # Simulate another active session (e.g. from another window / earlier run)
    ctx.repos["users"].create_session(
        user_id=user.id, token="other-session-token", created_at="2026-01-01T10:00:00",
        last_activity_at="2026-01-01T10:00:00",
    )

    with pytest.raises(AuthenticationError):
        auth.change_password("Wrong#Pass9999", "Fresh#Pass2027", "Fresh#Pass2027")
    with pytest.raises(ValidationError):
        auth.change_password(ADMIN_PASSWORD, "weak", "weak")
    with pytest.raises(ValidationError):
        auth.change_password(ADMIN_PASSWORD, "Fresh#Pass2027", "Mismatch#Pass2027")
    with pytest.raises(ValidationError):
        auth.change_password(ADMIN_PASSWORD, ADMIN_PASSWORD, ADMIN_PASSWORD)

    auth.change_password(ADMIN_PASSWORD, "Fresh#Pass2027", "Fresh#Pass2027")
    assert auth.is_authenticated  # current session continues with a fresh token
    assert auth.session_token != old_token

    refreshed = ctx.repos["users"].get_by_username("admin")
    assert not ctx.hasher.verify(refreshed.password_hash, ADMIN_PASSWORD)
    assert ctx.hasher.verify(refreshed.password_hash, "Fresh#Pass2027")
    assert ctx.repos["users"].get_session_by_token(old_token).revoked_at is not None
    other = ctx.repos["users"].get_session_by_token("other-session-token")
    assert other.revoked_at is not None and other.revoked_reason == "password_changed"

    auth.logout()
    with pytest.raises(AuthenticationError):
        auth.login("admin", ADMIN_PASSWORD)
    assert auth.login("admin", "Fresh#Pass2027").username == "admin"
    assert any(log.action == "auth.password_changed" for log in ctx.repos["audit"].list(limit=50))


# ------------------------------------------------------------ user management
def test_admin_can_manage_users_and_reset_revokes_sessions(admin_ctx):
    ctx = admin_ctx
    admin = ctx.auth.current_user
    acct_id = make_user(ctx, admin, "acct", "Accountant", ACCOUNTANT_PASSWORD)
    viewer_id = make_user(ctx, admin, "viewer", "Viewer", VIEWER_PASSWORD)
    assert len(ctx.users.list_users(admin)) == 3

    with pytest.raises(ConflictError):
        make_user(ctx, admin, "ACCT", "Viewer", VIEWER_PASSWORD)
    with pytest.raises(ValidationError):
        make_user(ctx, admin, "temp", "SuperUser", VIEWER_PASSWORD, )

    # Accountant signs in (creates an active session), then admin resets the password
    switch_login(ctx, "acct", ACCOUNTANT_PASSWORD)
    acct_token = ctx.auth.session_token
    assert ctx.repos["users"].get_session_by_token(acct_token).revoked_at is None
    switch_login(ctx, "admin", ADMIN_PASSWORD)

    with pytest.raises(ValidationError):
        ctx.users.reset_password(admin, admin.id, "Self#Reset2027", "Self#Reset2027")
    with pytest.raises(ValidationError):
        ctx.users.reset_password(admin, acct_id, "short", "short")
    ctx.users.reset_password(admin, acct_id, "Reset#Pass2027", "Reset#Pass2027")

    assert ctx.repos["users"].get_session_by_token(acct_token).revoked_at is not None
    with pytest.raises(AuthenticationError):
        ctx.auth.login("acct", ACCOUNTANT_PASSWORD)
    assert ctx.auth.login("acct", "Reset#Pass2027").role_name == "Accountant"

    # Role change and deactivation
    ctx.auth.logout()
    ctx.auth.login("admin", ADMIN_PASSWORD)
    ctx.users.change_role(admin, viewer_id, "Accountant")
    assert ctx.repos["users"].get_by_id(viewer_id).role_name == "Accountant"
    ctx.users.set_active(admin, viewer_id, False)
    assert ctx.repos["users"].get_by_id(viewer_id).is_active is False
    ctx.users.set_active(admin, viewer_id, True)
    assert ctx.repos["users"].get_by_id(viewer_id).is_active is True

    actions = [log.action for log in ctx.repos["audit"].list(limit=100)]
    for expected in ("user.created", "user.role_changed", "user.deactivated", "user.activated", "user.password_reset"):
        assert expected in actions

    activity = ctx.users.user_activity(admin, acct_id)
    assert activity and all(log.user_id == acct_id for log in activity)


def test_last_active_admin_is_protected(admin_ctx):
    ctx = admin_ctx
    admin = ctx.auth.current_user
    other_admin_id = make_user(ctx, admin, "owner2", "Admin", "Second#Admin2026")

    with pytest.raises(ValidationError):
        ctx.users.set_active(admin, admin.id, False)
    with pytest.raises(ValidationError):
        ctx.users.change_role(admin, admin.id, "Viewer")

    # Another admin can be deactivated while one active admin remains
    ctx.users.set_active(admin, other_admin_id, False)
    assert ctx.repos["users"].get_by_id(other_admin_id).is_active is False

    # owner2 signs in, reactivates and then deactivates the first admin
    ctx.repos["users"].update(other_admin_id, is_active=1)
    switch_login(ctx, "owner2", "Second#Admin2026")
    owner2 = ctx.auth.current_user
    ctx.users.set_active(owner2, admin.id, False)
    assert ctx.repos["users"].get_by_id(admin.id).is_active is False
    # owner2 is now the only active admin and cannot deactivate or demote themself
    with pytest.raises(ValidationError):
        ctx.users.set_active(owner2, other_admin_id, False)
    with pytest.raises(ValidationError):
        ctx.users.change_role(owner2, other_admin_id, "Viewer")


def test_unlock_user_clears_failed_attempts_and_lock(admin_ctx):
    ctx = admin_ctx
    admin = ctx.auth.current_user
    acct_id = make_user(ctx, admin, "acct", "Accountant", ACCOUNTANT_PASSWORD)
    ctx.auth.logout()
    for _ in range(ctx.settings.max_failed_logins()):
        with pytest.raises((AuthenticationError, AccountLockedError)):
            ctx.auth.login("acct", "Wrong#Pass9999")
    assert ctx.repos["users"].get_by_id(acct_id).is_locked()
    ctx.auth.login("admin", ADMIN_PASSWORD)
    ctx.users.unlock_user(admin, acct_id)
    target = ctx.repos["users"].get_by_id(acct_id)
    assert target.failed_login_attempts == 0 and target.locked_until is None
    ctx.auth.logout()
    assert ctx.auth.login("acct", ACCOUNTANT_PASSWORD).username == "acct"


# --------------------------------------------------------------- permissions
def test_role_permissions_are_enforced_in_services(admin_ctx):
    ctx = admin_ctx
    admin = ctx.auth.current_user
    make_user(ctx, admin, "acct", "Accountant", ACCOUNTANT_PASSWORD)
    make_user(ctx, admin, "viewer", "Viewer", VIEWER_PASSWORD)
    december = Period.for_month("2026-12")

    # Accountant: can record finances and export reports, cannot administer
    acct = switch_login(ctx, "acct", ACCOUNTANT_PASSWORD)
    assert {"income.create", "expenses.delete", "loans.create", "reports.export"} <= acct.permissions
    assert "users.manage" not in acct.permissions
    assert "settings.manage" not in acct.permissions
    assert "backup.create" not in acct.permissions
    assert "categories.manage" not in acct.permissions
    assert "audit_logs.view" not in acct.permissions

    income_id = add_income(ctx, acct, amount=1000, date="2026-12-03")
    assert ctx.income.list_income(acct, december)[0].id == income_id
    with pytest.raises(PermissionDeniedError):
        ctx.users.list_users(acct)
    with pytest.raises(PermissionDeniedError):
        ctx.categories.create_income_category(acct, "Freelance")
    with pytest.raises(PermissionDeniedError):
        ctx.settings.update_household(acct, "Hacked", "light")
    with pytest.raises(PermissionDeniedError):
        ctx.backup.create_backup(acct)
    with pytest.raises(PermissionDeniedError):
        ctx.audit.list_logs(acct)
    # Accountant can view reports and build documents (export is checked below)
    doc = ctx.reports.build_report(acct, "income", december)
    assert doc.title == "Income report"

    # Viewer: read-only dashboard and reports
    viewer = switch_login(ctx, "viewer", VIEWER_PASSWORD)
    assert viewer.permissions == frozenset({"dashboard.view", "reports.view"})
    overview = ctx.dashboard.get_overview(viewer, december)
    assert overview["income_total"] == pytest.approx(1000)
    assert ctx.reports.build_report(viewer, "income", december).summary
    with pytest.raises(PermissionDeniedError):
        add_income(ctx, viewer, amount=500, date="2026-12-04")
    with pytest.raises(PermissionDeniedError):
        ctx.income.list_income(viewer, december)
    with pytest.raises(PermissionDeniedError):
        ctx.expenses.list_expenses(viewer, december)
    with pytest.raises(PermissionDeniedError):
        ctx.loans.list_loans(viewer)
    with pytest.raises(PermissionDeniedError):
        ctx.reports.export_pdf(viewer, doc)
    with pytest.raises(PermissionDeniedError):
        ctx.categories.create_income_category(viewer, "Bonus")
    with pytest.raises(PermissionDeniedError):
        ctx.users.list_users(viewer)
    with pytest.raises(PermissionDeniedError):
        ctx.audit.list_logs(viewer)
    with pytest.raises(PermissionDeniedError):
        ctx.backup.restore_backup(viewer, ctx.paths.backups_dir / "x.hfbak", VIEWER_PASSWORD)


def test_audit_log_requires_permission_and_supports_search(admin_ctx):
    ctx = admin_ctx
    admin = ctx.auth.current_user
    add_income(ctx, admin, title="December salary", amount=5000, date="2026-12-02")
    logs = ctx.audit.list_logs(admin, search="income.created")
    assert logs and logs[0].action == "income.created"
    assert logs[0].username == "admin"
    assert "December salary" in (logs[0].new_values or "")
