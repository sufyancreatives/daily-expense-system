"""User, role and session models."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class Role:
    id: int
    name: str


@dataclass(frozen=True)
class User:
    id: int
    username: str
    password_hash: str
    role_id: int
    role_name: str
    is_active: bool
    failed_login_attempts: int
    locked_until: str | None
    password_changed_at: str
    last_login_at: str | None
    created_at: str
    updated_at: str

    def is_locked(self, at: datetime | None = None) -> bool:
        if not self.locked_until:
            return False
        moment = at or datetime.now()
        try:
            return moment < datetime.fromisoformat(self.locked_until)
        except ValueError:
            return False

    def lock_minutes_remaining(self, at: datetime | None = None) -> int:
        if not self.locked_until:
            return 0
        moment = at or datetime.now()
        try:
            seconds = (datetime.fromisoformat(self.locked_until) - moment).total_seconds()
        except ValueError:
            return 0
        return max(0, int((seconds + 59) // 60))


@dataclass(frozen=True)
class UserSession:
    id: int
    user_id: int
    token: str
    created_at: str
    last_activity_at: str
    expires_at: str | None
    revoked_at: str | None
    revoked_reason: str | None


@dataclass(frozen=True)
class CurrentUser:
    """Authenticated principal with the permissions loaded from the database."""

    id: int
    username: str
    role_id: int
    role_name: str
    permissions: frozenset[str] = field(default_factory=frozenset)

    def can(self, permission_key: str) -> bool:
        return permission_key in self.permissions
