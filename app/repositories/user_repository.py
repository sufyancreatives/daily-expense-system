"""User, role, permission and session queries."""
from __future__ import annotations

import sqlite3
from typing import Any

from app.database import Database
from app.models.user import CurrentUser, Role, User, UserSession

_USER_SELECT = """
    SELECT u.*, r.name AS role_name
    FROM users u JOIN roles r ON r.id = u.role_id
"""

_UPDATABLE_USER_FIELDS = {
    "role_id",
    "is_active",
    "failed_login_attempts",
    "locked_until",
    "password_hash",
    "password_changed_at",
    "last_login_at",
    "updated_at",
}


class UserRepository:
    def __init__(self, db: Database):
        self.db = db

    # -- mapping --------------------------------------------------------------
    @staticmethod
    def _to_user(row: sqlite3.Row) -> User:
        return User(
            id=row["id"],
            username=row["username"],
            password_hash=row["password_hash"],
            role_id=row["role_id"],
            role_name=row["role_name"],
            is_active=bool(row["is_active"]),
            failed_login_attempts=int(row["failed_login_attempts"]),
            locked_until=row["locked_until"],
            password_changed_at=row["password_changed_at"],
            last_login_at=row["last_login_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _to_session(row: sqlite3.Row) -> UserSession:
        return UserSession(
            id=row["id"],
            user_id=row["user_id"],
            token=row["token"],
            created_at=row["created_at"],
            last_activity_at=row["last_activity_at"],
            expires_at=row["expires_at"],
            revoked_at=row["revoked_at"],
            revoked_reason=row["revoked_reason"],
        )

    # -- users ----------------------------------------------------------------
    def count_users(self) -> int:
        return int(self.db.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])

    def count_active_admins(self, exclude_user_id: int | None = None) -> int:
        sql = (
            "SELECT COUNT(*) FROM users u JOIN roles r ON r.id = u.role_id "
            "WHERE r.name = 'Admin' AND u.is_active = 1"
        )
        params: list[Any] = []
        if exclude_user_id is not None:
            sql += " AND u.id <> ?"
            params.append(exclude_user_id)
        return int(self.db.conn.execute(sql, params).fetchone()[0])

    def get_by_id(self, user_id: int) -> User | None:
        row = self.db.conn.execute(_USER_SELECT + " WHERE u.id = ?", (user_id,)).fetchone()
        return self._to_user(row) if row else None

    def get_by_username(self, username: str) -> User | None:
        row = self.db.conn.execute(_USER_SELECT + " WHERE u.username = ?", (username,)).fetchone()
        return self._to_user(row) if row else None

    def list_users(self) -> list[User]:
        rows = self.db.conn.execute(_USER_SELECT + " ORDER BY u.username COLLATE NOCASE").fetchall()
        return [self._to_user(row) for row in rows]

    def create(
        self,
        *,
        username: str,
        password_hash: str,
        role_id: int,
        is_active: bool,
        password_changed_at: str,
        created_at: str,
        updated_at: str,
    ) -> int:
        cur = self.db.conn.execute(
            """
            INSERT INTO users (username, password_hash, role_id, is_active,
                               password_changed_at, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (username, password_hash, role_id, int(is_active), password_changed_at, created_at, updated_at),
        )
        return int(cur.lastrowid)

    def update(self, user_id: int, **fields: Any) -> None:
        clean = {key: value for key, value in fields.items() if key in _UPDATABLE_USER_FIELDS}
        if not clean:
            return
        assignments = ", ".join(f"{key} = ?" for key in clean)
        params = list(clean.values()) + [user_id]
        self.db.conn.execute(f"UPDATE users SET {assignments} WHERE id = ?", params)

    # -- roles & permissions --------------------------------------------------
    @staticmethod
    def _to_role(row: sqlite3.Row) -> Role:
        return Role(id=row["id"], name=row["name"])

    def list_roles(self) -> list[Role]:
        rows = self.db.conn.execute("SELECT id, name FROM roles ORDER BY id").fetchall()
        return [self._to_role(row) for row in rows]

    def get_role_by_id(self, role_id: int) -> Role | None:
        row = self.db.conn.execute("SELECT id, name FROM roles WHERE id = ?", (role_id,)).fetchone()
        return self._to_role(row) if row else None

    def get_role_by_name(self, name: str) -> Role | None:
        row = self.db.conn.execute("SELECT id, name FROM roles WHERE name = ?", (name,)).fetchone()
        return self._to_role(row) if row else None

    def permissions_for_role(self, role_id: int) -> frozenset[str]:
        rows = self.db.conn.execute(
            """
            SELECT p.permission_key FROM role_permissions rp
            JOIN permissions p ON p.id = rp.permission_id
            WHERE rp.role_id = ?
            """,
            (role_id,),
        ).fetchall()
        return frozenset(row["permission_key"] for row in rows)

    def build_principal(self, user: User) -> CurrentUser:
        return CurrentUser(
            id=user.id,
            username=user.username,
            role_id=user.role_id,
            role_name=user.role_name,
            permissions=self.permissions_for_role(user.role_id),
        )

    # -- sessions -------------------------------------------------------------
    def create_session(self, *, user_id: int, token: str, created_at: str, last_activity_at: str) -> int:
        cur = self.db.conn.execute(
            """
            INSERT INTO user_sessions (user_id, token, created_at, last_activity_at)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, token, created_at, last_activity_at),
        )
        return int(cur.lastrowid)

    def get_session_by_token(self, token: str) -> UserSession | None:
        row = self.db.conn.execute("SELECT * FROM user_sessions WHERE token = ?", (token,)).fetchone()
        return self._to_session(row) if row else None

    def touch_session(self, session_id: int, at: str) -> None:
        self.db.conn.execute(
            "UPDATE user_sessions SET last_activity_at = ? WHERE id = ?", (at, session_id)
        )

    def revoke_session(self, session_id: int, at: str, reason: str) -> None:
        self.db.conn.execute(
            "UPDATE user_sessions SET revoked_at = ?, revoked_reason = ? WHERE id = ? AND revoked_at IS NULL",
            (at, reason, session_id),
        )

    def revoke_active_sessions(
        self, user_id: int, at: str, reason: str, except_session_id: int | None = None
    ) -> int:
        sql = "UPDATE user_sessions SET revoked_at = ?, revoked_reason = ? WHERE user_id = ? AND revoked_at IS NULL"
        params: list[Any] = [at, reason, user_id]
        if except_session_id is not None:
            sql += " AND id <> ?"
            params.append(except_session_id)
        cur = self.db.conn.execute(sql, params)
        return int(cur.rowcount)

    def active_session_count(self, user_id: int) -> int:
        row = self.db.conn.execute(
            "SELECT COUNT(*) FROM user_sessions WHERE user_id = ? AND revoked_at IS NULL", (user_id,)
        ).fetchone()
        return int(row[0])
