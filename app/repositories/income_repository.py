"""Income record queries."""
from __future__ import annotations

import sqlite3

from app.database import Database
from app.models.income import IncomeRecord

_SELECT = """
    SELECT i.*, c.name AS category_name, u.username AS created_by_name
    FROM income i
    JOIN income_categories c ON c.id = i.category_id
    JOIN users u ON u.id = i.created_by
"""

_WRITABLE = {
    "category_id",
    "title",
    "amount",
    "income_type",
    "received_date",
    "description",
    "updated_at",
}


class IncomeRepository:
    def __init__(self, db: Database):
        self.db = db

    @staticmethod
    def _to_model(row: sqlite3.Row) -> IncomeRecord:
        return IncomeRecord(
            id=row["id"],
            title=row["title"],
            category_id=row["category_id"],
            category_name=row["category_name"],
            amount=row["amount"],
            income_type=row["income_type"],
            received_date=row["received_date"],
            description=row["description"],
            created_by=row["created_by"],
            created_by_name=row["created_by_name"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def create(self, data: dict) -> int:
        cur = self.db.conn.execute(
            """
            INSERT INTO income (category_id, title, amount, income_type, received_date,
                                description, created_by, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["category_id"],
                data["title"],
                data["amount"],
                data["income_type"],
                data["received_date"],
                data["description"],
                data["created_by"],
                data["created_at"],
                data["updated_at"],
            ),
        )
        return int(cur.lastrowid)

    def update(self, income_id: int, **fields) -> None:
        clean = {key: value for key, value in fields.items() if key in _WRITABLE}
        if not clean:
            return
        assignments = ", ".join(f"{key} = ?" for key in clean)
        self.db.conn.execute(
            f"UPDATE income SET {assignments} WHERE id = ? AND deleted_at IS NULL",
            [*clean.values(), income_id],
        )

    def soft_delete(self, income_id: int, user_id: int, at: str) -> None:
        self.db.conn.execute(
            "UPDATE income SET deleted_at = ?, deleted_by = ?, updated_at = ? "
            "WHERE id = ? AND deleted_at IS NULL",
            (at, user_id, at, income_id),
        )

    def get(self, income_id: int) -> IncomeRecord | None:
        row = self.db.conn.execute(
            _SELECT + " WHERE i.id = ? AND i.deleted_at IS NULL", (income_id,)
        ).fetchone()
        return self._to_model(row) if row else None

    def list_for_period(self, start: str, end: str, search: str | None = None) -> list[IncomeRecord]:
        sql = _SELECT + " WHERE i.deleted_at IS NULL AND i.received_date BETWEEN ? AND ?"
        params: list = [start, end]
        if search and search.strip():
            like = f"%{search.strip()}%"
            sql += " AND (i.title LIKE ? OR i.description LIKE ? OR c.name LIKE ?)"
            params += [like, like, like]
        sql += " ORDER BY i.received_date DESC, i.id DESC"
        return [self._to_model(row) for row in self.db.conn.execute(sql, params)]
