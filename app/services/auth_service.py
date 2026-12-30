"""Authentication, sessions, lockout and password management.

Sessions are persisted in ``user_sessions`` so that password changes and
administrative resets can revoke every existing session of a user.
"""
from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.database import Database
from app.errors import (
    AccountLockedError,
    AuthenticationError,
    ConflictError,
    ValidationError,
)
from app.models.user import CurrentUser, User
from app.repositories.user_repository import UserRepository
from app.services.audit_service import AuditService
from app.services.security import PasswordHasherService
from app.services.settings_service import SettingsService
from app.utils.date_helpers import now_iso
from app.utils.validators import normalize_username, validate_password, validate_username

GENERIC_LOGIN_ERROR = "Invalid username or password."


@dataclass
class _SessionState:
    session_id: int
    token: str
    user: CurrentUser
    created_at: datetime
    last_activity: datetime
    locked: bool = False
    locked_reason: str = ""


class AuthService:
    def __init__(
        self,
        db: Database,
        users: UserRepository,
        settings: SettingsService,
        audit: AuditService,
        hasher: PasswordHasherService | None = None,
    ):
        self.db = db
        self.users = users
        self.settings = settings
        self.audit = audit
        self.hasher = hasher or PasswordHasherService()
        self._session: _SessionState | None = None
        self._last_session_persist: datetime | None = None
        self._unlock_failures = 0

    # ------------------------------------------------------------------ state
    @property
    def current_user(self) -> CurrentUser | None:
        return self._session.user if self._session else None

    @property
    def session_token(self) -> str | None:
        return self._session.token if self._session else None

    @property
    def is_authenticated(self) -> bool:
        return self._session is not None

    @property
    def is_locked(self) -> bool:
        return bool(self._session and self._session.locked)

    @property
    def last_activity(self) -> datetime | None:
        return self._session.last_activity if self._session else None

    def needs_setup(self) -> bool:
        return self.users.count_users() == 0

    # ------------------------------------------------------------- first run
    def create_initial_admin(self, username, password, confirm_password) -> int:
        """Create the first Admin account. Only possible on an empty database."""
        clean_username = validate_username(username)
        min_len = self.settings.min_password_length()
        clean_password = validate_password(password, clean_username, min_len)
        if clean_password != (confirm_password or ""):
            raise ValidationError("Password and confirmation do not match.")
        role = self.users.get_role_by_name("Admin")
        if role is None:
            raise ConflictError("Admin role is missing from the database.")
        password_hash = self.hasher.hash(clean_password)
        ts = now_iso()
        with self.db.transaction():
            if self.users.count_users() > 0:
                raise ConflictError("Initial setup has already been completed.")
            user_id = self.users.create(
                username=clean_username,
                password_hash=password_hash,
                role_id=role.id,
                is_active=True,
                password_changed_at=ts,
                created_at=ts,
                updated_at=ts,
            )
            self.audit.log(
                "setup.admin_created",
                actor_id=user_id,
                entity_type="user",
                entity_id=user_id,
                new={"username": clean_username, "role": "Admin"},
            )
        return user_id

    # ------------------------------------------------------------------ login
    def _principal_for(self, user_id: int) -> CurrentUser:
        user = self.users.get_by_id(user_id)
        if user is None:
            raise AuthenticationError(GENERIC_LOGIN_ERROR)
        return self.users.build_principal(user)

    def login(self, username, password) -> CurrentUser:
        raw_username = normalize_username(username)[:64]
        candidate = str(password or "")
        if not raw_username or not candidate:
            self.audit.log(
                "auth.login_failed",
                new={"username": raw_username, "reason": "missing_credentials"},
            )
            raise AuthenticationError(GENERIC_LOGIN_ERROR)

        now = datetime.now()
        ts = now.isoformat(timespec="seconds")
        user = self.users.get_by_username(raw_username)

        if user is None:
            self.hasher.dummy_verify(candidate)
            self.audit.log(
                "auth.login_failed",
                new={"username": raw_username, "reason": "invalid_credentials"},
            )
            raise AuthenticationError(GENERIC_LOGIN_ERROR)

        failed_so_far = user.failed_login_attempts
        if user.locked_until:
            try:
                locked_until = datetime.fromisoformat(user.locked_until)
            except ValueError:
                locked_until = now - timedelta(seconds=1)
            if now < locked_until:
                remaining = max(1, int(((locked_until - now).total_seconds() + 59) // 60))
                self.audit.log(
                    "auth.login_failed",
                    actor_id=user.id,
                    entity_type="user",
                    entity_id=user.id,
                    new={"username": user.username, "reason": "account_locked"},
                )
                raise AccountLockedError(
                    f"Account is temporarily locked. Try again in {remaining} minute(s).",
                    locked_until=user.locked_until,
                )
            # The lock has expired: start counting from zero again.
            failed_so_far = 0
            self.users.update(
                user.id, failed_login_attempts=0, locked_until=None, updated_at=ts
            )

        if not user.is_active:
            self.hasher.dummy_verify(candidate)
            self.audit.log(
                "auth.login_failed",
                actor_id=user.id,
                entity_type="user",
                entity_id=user.id,
                new={"username": user.username, "reason": "account_inactive"},
            )
            raise AuthenticationError(GENERIC_LOGIN_ERROR)

        if not self.hasher.verify(user.password_hash, candidate):
            attempts = failed_so_far + 1
            max_attempts = self.settings.max_failed_logins()
            if attempts >= max_attempts:
                lock_minutes = self.settings.lockout_minutes()
                until = now + timedelta(minutes=lock_minutes)
                until_iso = until.isoformat(timespec="seconds")
                with self.db.transaction():
                    self.users.update(
                        user.id,
                        failed_login_attempts=attempts,
                        locked_until=until_iso,
                        updated_at=ts,
                    )
                    self.audit.log(
                        "auth.account_locked",
                        actor_id=user.id,
                        entity_type="user",
                        entity_id=user.id,
                        new={
                            "username": user.username,
                            "failed_attempts": attempts,
                            "locked_until": until_iso,
                            "lockout_minutes": lock_minutes,
                        },
                    )
                raise AccountLockedError(
                    f"Too many failed attempts. Account locked for {lock_minutes} minute(s).",
                    locked_until=until_iso,
                )
            with self.db.transaction():
                self.users.update(
                    user.id, failed_login_attempts=attempts, updated_at=ts
                )
                self.audit.log(
                    "auth.login_failed",
                    actor_id=user.id,
                    entity_type="user",
                    entity_id=user.id,
                    new={
                        "username": user.username,
                        "reason": "invalid_credentials",
                        "failed_attempts": attempts,
                    },
                )
            raise AuthenticationError(GENERIC_LOGIN_ERROR)

        # Successful authentication -----------------------------------------
        token = secrets.token_urlsafe(32)
        new_hash = self.hasher.hash(candidate) if self.hasher.needs_rehash(user.password_hash) else None
        with self.db.transaction():
            fields = {
                "failed_login_attempts": 0,
                "locked_until": None,
                "last_login_at": ts,
                "updated_at": ts,
            }
            if new_hash:
                fields["password_hash"] = new_hash
            self.users.update(user.id, **fields)
            # Any session left over from a previous run is superseded.
            superseded = self.users.revoke_active_sessions(user.id, ts, "superseded")
            session_id = self.users.create_session(
                user_id=user.id, token=token, created_at=ts, last_activity_at=ts
            )
            principal = self._principal_for(user.id)
            self.audit.log(
                "auth.login_success",
                actor_id=user.id,
                entity_type="session",
                entity_id=session_id,
                new={
                    "username": user.username,
                    "role": principal.role_name,
                    "superseded_sessions": superseded,
                },
            )
        self._session = _SessionState(
            session_id=session_id,
            token=token,
            user=principal,
            created_at=now,
            last_activity=now,
        )
        self._last_session_persist = now
        self._unlock_failures = 0
        return principal

    # ------------------------------------------------------------------ logout
    def logout(self) -> None:
        session = self._session
        if session is None:
            return
        ts = now_iso()
        try:
            with self.db.transaction():
                self.users.revoke_session(session.session_id, ts, "logout")
                self.audit.log(
                    "auth.logout",
                    actor_id=session.user.id,
                    entity_type="session",
                    entity_id=session.session_id,
                    new={"username": session.user.username},
                )
        finally:
            self._session = None
            self._last_session_persist = None
            self._unlock_failures = 0

    def _revoke_and_clear(self, reason: str) -> None:
        session = self._session
        if session is None:
            return
        try:
            self.users.revoke_session(session.session_id, now_iso(), reason)
        finally:
            self._session = None
            self._last_session_persist = None
            self._unlock_failures = 0

    # ------------------------------------------------------------- activity
    def touch(self) -> None:
        """Record user activity; persists to the session row at most once a minute."""
        session = self._session
        if session is None or session.locked:
            return
        now = datetime.now()
        session.last_activity = now
        if self._last_session_persist is None or (now - self._last_session_persist).total_seconds() >= 60:
            self._last_session_persist = now
            try:
                self.users.touch_session(session.session_id, now.isoformat(timespec="seconds"))
            except Exception:  # activity tracking must never break the UI
                pass

    def is_timed_out(self, now: datetime | None = None) -> bool:
        session = self._session
        if session is None or session.locked:
            return False
        moment = now or datetime.now()
        timeout = timedelta(minutes=self.settings.session_timeout_minutes())
        return (moment - session.last_activity) > timeout

    def lock(self, reason: str = "manual") -> None:
        session = self._session
        if session is None or session.locked:
            return
        session.locked = True
        session.locked_reason = reason
        ts = now_iso()
        try:
            with self.db.transaction():
                self.users.touch_session(session.session_id, ts)
                self.audit.log(
                    "auth.session_locked",
                    actor_id=session.user.id,
                    entity_type="session",
                    entity_id=session.session_id,
                    new={"reason": reason},
                )
        except Exception:
            pass

    def unlock(self, password) -> None:
        """Unlock a locked session after re-entering the password."""
        session = self._session
        if session is None:
            raise AuthenticationError("Your session has ended. Please sign in again.")
        if not session.locked:
            self.touch()
            return
        now = datetime.now()
        user = self.users.get_by_id(session.user.id)
        if user is None or not user.is_active:
            self._revoke_and_clear("unlock_denied_inactive")
            raise AuthenticationError("Your account is no longer active. Please sign in again.")
        if not self.hasher.verify(user.password_hash, str(password or "")):
            self._unlock_failures += 1
            self.audit.log(
                "auth.unlock_failed",
                actor_id=user.id,
                entity_type="session",
                entity_id=session.session_id,
                new={"username": user.username, "failed_attempts": self._unlock_failures},
            )
            if self._unlock_failures >= self.settings.max_failed_logins():
                self._revoke_and_clear("unlock_failed_too_many_times")
                raise AuthenticationError("Too many failed attempts. Please sign in again.")
            raise AuthenticationError("Incorrect password.")
        session.locked = False
        session.locked_reason = ""
        session.last_activity = now
        self._unlock_failures = 0
        ts = now.isoformat(timespec="seconds")
        self._last_session_persist = now
        with self.db.transaction():
            self.users.touch_session(session.session_id, ts)
            self.audit.log(
                "auth.session_unlocked",
                actor_id=user.id,
                entity_type="session",
                entity_id=session.session_id,
                new={"username": user.username},
            )

    # --------------------------------------------------------- re-confirmation
    def verify_current_password(self, user_id: int, password: str, audit_failure: bool = True) -> bool:
        """Check the signed-in user's password for a sensitive action."""
        user = self.users.get_by_id(user_id)
        if user is None or not user.is_active:
            return False
        ok = self.hasher.verify(user.password_hash, str(password or ""))
        if ok:
            self.touch()
        elif audit_failure:
            self.audit.log(
                "auth.confirmation_failed",
                actor_id=user_id,
                entity_type="user",
                entity_id=user_id,
                new={"username": user.username},
            )
        return ok

    def confirm_password(self, password) -> bool:
        session = self._session
        if session is None or session.locked:
            return False
        return self.verify_current_password(session.user.id, password)

    # -------------------------------------------------------- change password
    def change_password(self, current_password, new_password, confirm_password) -> None:
        session = self._session
        if session is None:
            raise AuthenticationError("You must be signed in to change your password.")
        if session.locked:
            raise AuthenticationError("Unlock the application before changing your password.")
        user = self.users.get_by_id(session.user.id)
        if user is None or not user.is_active:
            self._revoke_and_clear("password_change_inactive")
            raise AuthenticationError("Your account is no longer active.")

        if not self.hasher.verify(user.password_hash, str(current_password or "")):
            self.audit.log(
                "auth.password_change_failed",
                actor_id=user.id,
                entity_type="user",
                entity_id=user.id,
                new={"reason": "incorrect_current_password"},
            )
            raise AuthenticationError("Current password is incorrect.")

        clean_new = validate_password(new_password, user.username, self.settings.min_password_length())
        if clean_new != (confirm_password or ""):
            raise ValidationError("New password and confirmation do not match.")
        if clean_new == str(current_password or ""):
            raise ValidationError("New password must be different from the current password.")

        new_hash = self.hasher.hash(clean_new)
        ts = now_iso()
        new_token = secrets.token_urlsafe(32)
        with self.db.transaction():
            self.users.update(
                user.id,
                password_hash=new_hash,
                password_changed_at=ts,
                updated_at=ts,
            )
            revoked = self.users.revoke_active_sessions(user.id, ts, "password_changed")
            new_session_id = self.users.create_session(
                user_id=user.id, token=new_token, created_at=ts, last_activity_at=ts
            )
            self.audit.log(
                "auth.password_changed",
                actor_id=user.id,
                entity_type="user",
                entity_id=user.id,
                new={"username": user.username, "sessions_revoked": revoked},
            )
        now = datetime.now()
        self._session = _SessionState(
            session_id=new_session_id,
            token=new_token,
            user=session.user,
            created_at=now,
            last_activity=now,
        )
        self._last_session_persist = now

    # ------------------------------------------------------------- inspection
    def get_user(self, user_id: int) -> User | None:
        return self.users.get_by_id(user_id)

    def principal_for(self, user: User) -> CurrentUser:
        return self.users.build_principal(user)
