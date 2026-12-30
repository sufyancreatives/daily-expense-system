"""Expense, expense payment and recurring template queries."""
from __future__ import annotations

import sqlite3

from app.database import Database
from app.models.expense import Expense, ExpensePayment

_SELECT = """
    SELECT e.*, c.name AS category_name, u.username AS created_by_name
    FROM expenses e
    JOIN expense_categories c ON c.id = e.category_id
    JOIN users u ON u.id = e.created_by
"""

_WRITABLE = {
    "category_id",
    "title",
    "amount",
    "expected_amount",
    "paid_amount",
    "expense_type",
    "status",
    "expense_date",
    "billing_month",
    "due_date",
    "paid_date",
    "payment_method",
    "description",
    "updated_at",
}

_PAYMENT_SELECT = """
    SELECT p.*, u.username AS created_by_name
    FROM expense_payments p
    JOIN users u ON u.id = p.created_by
"""


class ExpenseRepository:
    def __init__(self, db: Database):
        self.db = db

    # -- mapping --------------------------------------------------------------
    @staticmethod
    def _to_model(row: sqlite3.Row) -> Expense:
        return Expense(
            id=row["id"],
            title=row["title"],
            category_id=row["category_id"],
            category_name=row["category_name"],
            recurring_template_id=row["recurring_template_id"],
            amount=row["amount"],
            expected_amount=row["expected_amount"],
            paid_amount=row["paid_amount"],
            expense_type=row["expense_type"],
            status=row["status"],
            expense_date=row["expense_date"],
            billing_month=row["billing_month"],
            due_date=row["due_date"],
            paid_date=row["paid_date"],
            payment_method=row["payment_method"],
            description=row["description"],
            created_by=row["created_by"],
            created_by_name=row["created_by_name"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _to_payment(row: sqlite3.Row) -> ExpensePayment:
        return ExpensePayment(
            id=row["id"],
            expense_id=row["expense_id"],
            amount=row["amount"],
            payment_date=row["payment_date"],
            payment_method=row["payment_method"],
            notes=row["notes"],
            created_by=row["created_by"],
            created_by_name=row["created_by_name"],
            created_at=row["created_at"],
        )

    # -- expenses -------------------------------------------------------------
    def create(self, data: dict) -> int:
        cur = self.db.conn.execute(
            """
            INSERT INTO expenses (category_id, recurring_template_id, title, amount, expected_amount,
                                  paid_amount, expense_type, status, expense_date, billing_month,
                                  due_date, paid_date, payment_method, description,
                                  created_by, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["category_id"],
                data.get("recurring_template_id"),
                data["title"],
                data["amount"],
                data.get("expected_amount"),
                data["paid_amount"],
                data["expense_type"],
                data["status"],
                data["expense_date"],
                data["billing_month"],
                data.get("due_date"),
                data.get("paid_date"),
                data.get("payment_method", ""),
                data.get("description", ""),
                data["created_by"],
                data["created_at"],
                data["updated_at"],
            ),
        )
        return int(cur.lastrowid)

    def update(self, expense_id: int, **fields) -> None:
        clean = {key: value for key, value in fields.items() if key in _WRITABLE}
        if not clean:
            return
        assignments = ", ".join(f"{key} = ?" for key in clean)
        self.db.conn.execute(
            f"UPDATE expenses SET {assignments} WHERE id = ? AND deleted_at IS NULL",
            [*clean.values(), expense_id],
        )

    def soft_delete(self, expense_id: int, user_id: int, at: str) -> None:
        self.db.conn.execute(
            "UPDATE expenses SET deleted_at = ?, deleted_by = ?, updated_at = ? "
            "WHERE id = ? AND deleted_at IS NULL",
            (at, user_id, at, expense_id),
        )
        self.db.conn.execute(
            "UPDATE expense_payments SET deleted_at = ?, deleted_by = ? "
            "WHERE expense_id = ? AND deleted_at IS NULL",
            (at, user_id, expense_id),
        )

    def get(self, expense_id: int) -> Expense | None:
        row = self.db.conn.execute(
            _SELECT + " WHERE e.id = ? AND e.deleted_at IS NULL", (expense_id,)
        ).fetchone()
        return self._to_model(row) if row else None

    def list_for_period(
        self,
        start: str,
        end: str,
        expense_type: str | None = None,
        status: str | None = None,
        search: str | None = None,
    ) -> list[Expense]:
        sql = _SELECT + " WHERE e.deleted_at IS NULL AND e.expense_date BETWEEN ? AND ?"
        params: list = [start, end]
        if expense_type:
            sql += " AND e.expense_type = ?"
            params.append(expense_type)
        if status:
            sql += " AND e.status = ?"
            params.append(status)
        if search and search.strip():
            like = f"%{search.strip()}%"
            sql += " AND (e.title LIKE ? OR e.description LIKE ? OR c.name LIKE ?)"
            params += [like, like, like]
        sql += " ORDER BY e.expense_date DESC, e.id DESC"
        return [self._to_model(row) for row in self.db.conn.execute(sql, params)]

    def exists_for_template_month(self, template_id: int, month_key: str) -> bool:
        row = self.db.conn.execute(
            "SELECT 1 FROM expenses WHERE recurring_template_id = ? AND billing_month = ? LIMIT 1",
            (template_id, month_key),
        ).fetchone()
        return row is not None

    # -- payments -------------------------------------------------------------
    def insert_payment(self, data: dict) -> int:
        cur = self.db.conn.execute(
            """
            INSERT INTO expense_payments (expense_id, amount, payment_date, payment_method,
                                          notes, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["expense_id"],
                data["amount"],
                data["payment_date"],
                data.get("payment_method", ""),
                data.get("notes", ""),
                data["created_by"],
                data["created_at"],
            ),
        )
        return int(cur.lastrowid)

    def list_payments(self, expense_id: int) -> list[ExpensePayment]:
        rows = self.db.conn.execute(
            _PAYMENT_SELECT + " WHERE p.expense_id = ? AND p.deleted_at IS NULL "
            "ORDER BY p.payment_date DESC, p.id DESC",
            (expense_id,),
        ).fetchall()
        return [self._to_payment(row) for row in rows]

    def get_payment(self, payment_id: int) -> ExpensePayment | None:
        row = self.db.conn.execute(
            _PAYMENT_SELECT + " WHERE p.id = ? AND p.deleted_at IS NULL", (payment_id,)
        ).fetchone()
        return self._to_payment(row) if row else None

    def soft_delete_payment(self, payment_id: int, user_id: int, at: str) -> None:
        self.db.conn.execute(
            "UPDATE expense_payments SET deleted_at = ?, deleted_by = ? WHERE id = ? AND deleted_at IS NULL",
            (at, user_id, payment_id),
        )
