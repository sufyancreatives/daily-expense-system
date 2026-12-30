"""Audit log queries."""
from __future__ import annotations

from app.database import Database
from app.models.audit import AuditLog


class AuditRepository:
    def __init__(self, db: Database):
        self.db = db

    def insert(
        self,
        *,
        user_id: int | None,
        action: str,
        entity_type: str | None,
        entity_id: int | None,
        old_values: str | None,
        new_values: str | None,
        created_at: str,
    ) -> int:
        cur = self.db.conn.execute(
            """
            INSERT INTO audit_logs (user_id, action, entity_type, entity_id,
                                    old_values, new_values, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, action, entity_type, entity_id, old_values, new_values, created_at),
        )
        return int(cur.lastrowid)

    def list(
        self, search: str | None = None, limit: int = 300, user_id: int | None = None
    ) -> list[AuditLog]:
        sql = """
            SELECT a.*, COALESCE(u.username, 'system') AS username
            FROM audit_logs a
            LEFT JOIN users u ON u.id = a.user_id
            WHERE 1 = 1
        """
        params: list = []
        if user_id is not None:
            sql += " AND a.user_id = ?"
            params.append(user_id)
        if search and search.strip():
            like = f"%{search.strip()}%"
            sql += (
                " AND (a.action LIKE ? OR COALESCE(a.entity_type,'') LIKE ? "
                "OR COALESCE(a.old_values,'') LIKE ? OR COALESCE(a.new_values,'') LIKE ? "
                "OR COALESCE(u.username,'') LIKE ?)"
            )
            params += [like, like, like, like, like]
        sql += " ORDER BY a.id DESC LIMIT ?"
        params.append(int(limit))
        rows = self.db.conn.execute(sql, params).fetchall()
        return [
            AuditLog(
                id=row["id"],
                user_id=row["user_id"],
                username=row["username"],
                action=row["action"],
                entity_type=row["entity_type"],
                entity_id=row["entity_id"],
                old_values=row["old_values"],
                new_values=row["new_values"],
                created_at=row["created_at"],
            )
            for row in rows
        ]
