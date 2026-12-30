"""Administrative user management (create, role, activation, unlock, reset)."""
from __future__ import annotations

from app.database import Database
from app.errors import ConflictError, NotFoundError, ValidationError
from app.models.user import Role, User
from app.repositories.user_repository import UserRepository
from app.services.audit_service import AuditService
from app.services.permission_service import PermissionService
from app.services.security import PasswordHasherService
from app.services.settings_service import SettingsService
from app.utils.date_helpers import now_iso
from app.utils.validators import normalize_username, validate_password, validate_username


class UserService:
    def __init__(
        self,
        db: Database,
        users: UserRepository,
        audit: AuditService,
        permissions: PermissionService,
        settings: SettingsService,
        hasher: PasswordHasherService,
    ):
        self.db = db
        self.users = users
        self.audit = audit
        self.permissions = permissions
        self.settings = settings
        self.hasher = hasher

    def _target(self, user_id: int) -> User:
        user = self.users.get_by_id(user_id)
        if user is None:
            raise NotFoundError("User not found.")
        return user

    def _role(self, role_name: str) -> Role:
        role = self.users.get_role_by_name(str(role_name or "").strip())
        if role is None:
            raise ValidationError("Choose a valid role.")
        return role

    def _is_last_active_admin(self, target: User) -> bool:
        if target.role_name != "Admin" or not target.is_active:
            return False
        return self.users.count_active_admins(exclude_user_id=target.id) == 0

    # -- queries ---------------------------------------------------------------
    def list_users(self, actor) -> list[User]:
        self.permissions.require(actor, "users.manage")
        return self.users.list_users()

    def list_roles(self, actor) -> list[Role]:
        self.permissions.require(actor, "users.manage")
        return self.users.list_roles()

    def user_activity(self, actor, user_id: int, limit: int = 100):
        self.permissions.require(actor, "audit_logs.view")
        return self.audit.repo.list(limit=limit, user_id=user_id)

    # -- commands ----------------------------------------------------------------
    def create_user(self, actor, username, role_name, password, confirm_password) -> int:
        self.permissions.require(actor, "users.manage")
        clean_username = validate_username(username)
        role = self._role(role_name)
        clean_password = validate_password(password, clean_username, self.settings.min_password_length())
        if clean_password != (confirm_password or ""):
            raise ValidationError("Password and confirmation do not match.")
        if self.users.get_by_username(clean_username) is not None:
            raise ConflictError("That username is already taken.")
        password_hash = self.hasher.hash(clean_password)
        ts = now_iso()
        with self.db.transaction():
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
                "user.created",
                actor_id=actor.id,
                entity_type="user",
                entity_id=user_id,
                new={"username": clean_username, "role": role.name, "is_active": True},
            )
        return user_id

    def change_role(self, actor, user_id: int, role_name: str) -> None:
        self.permissions.require(actor, "users.manage")
        target = self._target(user_id)
        role = self._role(role_name)
        if target.role_name == role.name:
            return
        if target.id == actor.id:
            raise ValidationError("You cannot change your own role.")
        if target.role_name == "Admin" and role.name != "Admin" and self._is_last_active_admin(target):
            raise ConflictError("At least one active Admin must remain.")
        ts = now_iso()
        with self.db.transaction():
            self.users.update(target.id, role_id=role.id, updated_at=ts)
            self.audit.log(
                "user.role_changed",
                actor_id=actor.id,
                entity_type="user",
                entity_id=target.id,
                old={"username": target.username, "role": target.role_name},
                new={"username": target.username, "role": role.name},
            )

    def set_active(self, actor, user_id: int, active: bool) -> None:
        self.permissions.require(actor, "users.manage")
        target = self._target(user_id)
        active = bool(active)
        if target.is_active == active:
            return
        if target.id == actor.id and not active:
            raise ValidationError("You cannot deactivate your own account.")
        if not active and self._is_last_active_admin(target):
            raise ConflictError("At least one active Admin must remain.")
        ts = now_iso()
        with self.db.transaction():
            self.users.update(target.id, is_active=active, updated_at=ts)
            revoked = 0
            if not active:
                revoked = self.users.revoke_active_sessions(target.id, ts, "deactivated")
            self.audit.log(
                "user.activated" if active else "user.deactivated",
                actor_id=actor.id,
                entity_type="user",
                entity_id=target.id,
                old={"username": target.username, "is_active": target.is_active},
                new={"username": target.username, "is_active": active, "sessions_revoked": revoked},
            )

    def unlock_user(self, actor, user_id: int) -> None:
        self.permissions.require(actor, "users.manage")
        target = self._target(user_id)
        ts = now_iso()
        with self.db.transaction():
            self.users.update(
                target.id, failed_login_attempts=0, locked_until=None, updated_at=ts
            )
            self.audit.log(
                "user.unlocked",
                actor_id=actor.id,
                entity_type="user",
                entity_id=target.id,
                old={"username": target.username, "locked_until": target.locked_until},
                new={"username": target.username, "locked_until": None, "failed_login_attempts": 0},
            )

    def reset_password(self, actor, user_id: int, new_password, confirm_password) -> None:
        self.permissions.require(actor, "users.manage")
        target = self._target(user_id)
        if target.id == actor.id:
            raise ValidationError("Use Change password to update your own password.")
        clean = validate_password(new_password, target.username, self.settings.min_password_length())
        if clean != (confirm_password or ""):
            raise ValidationError("Password and confirmation do not match.")
        new_hash = self.hasher.hash(clean)
        ts = now_iso()
        with self.db.transaction():
            self.users.update(
                target.id,
                password_hash=new_hash,
                password_changed_at=ts,
                failed_login_attempts=0,
                locked_until=None,
                updated_at=ts,
            )
            revoked = self.users.revoke_active_sessions(target.id, ts, "password_reset")
            self.audit.log(
                "user.password_reset",
                actor_id=actor.id,
                entity_type="user",
                entity_id=target.id,
                new={"username": target.username, "sessions_revoked": revoked},
            )
