"""Category and recurring-template queries."""
from __future__ import annotations

import sqlite3

from app.database import Database
from app.models.category import ExpenseCategory, IncomeCategory, RecurringTemplate


class CategoryRepository:
    def __init__(self, db: Database):
        self.db = db

    # -- mapping --------------------------------------------------------------
    @staticmethod
    def _to_income(row: sqlite3.Row) -> IncomeCategory:
        return IncomeCategory(
            id=row["id"],
            name=row["name"],
            is_active=bool(row["is_active"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _to_expense(row: sqlite3.Row) -> ExpenseCategory:
        return ExpenseCategory(
            id=row["id"],
            name=row["name"],
            expense_type=row["expense_type"],
            is_active=bool(row["is_active"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _to_template(row: sqlite3.Row) -> RecurringTemplate:
        return RecurringTemplate(
            id=row["id"],
            category_id=row["category_id"],
            category_name=row["category_name"],
            title=row["title"],
            expected_amount=row["expected_amount"],
            due_day=row["due_day"],
            notes=row["notes"],
            is_active=bool(row["is_active"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            times_generated=int(row["times_generated"]),
        )

    # -- income categories ----------------------------------------------------
    def list_income(self, active_only: bool = False) -> list[IncomeCategory]:
        sql = "SELECT * FROM income_categories"
        if active_only:
            sql += " WHERE is_active = 1"
        sql += " ORDER BY name COLLATE NOCASE"
        return [self._to_income(row) for row in self.db.conn.execute(sql)]

    def get_income(self, category_id: int) -> IncomeCategory | None:
        row = self.db.conn.execute("SELECT * FROM income_categories WHERE id = ?", (category_id,)).fetchone()
        return self._to_income(row) if row else None

    def find_income_by_name(self, name: str) -> IncomeCategory | None:
        row = self.db.conn.execute(
            "SELECT * FROM income_categories WHERE name = ? COLLATE NOCASE", (name,)
        ).fetchone()
        return self._to_income(row) if row else None

    def create_income(self, name: str, at: str) -> int:
        cur = self.db.conn.execute(
            "INSERT INTO income_categories (name, is_active, created_at, updated_at) VALUES (?, 1, ?, ?)",
            (name, at, at),
        )
        return int(cur.lastrowid)

    def update_income(self, category_id: int, name: str, is_active: bool, at: str) -> None:
        self.db.conn.execute(
            "UPDATE income_categories SET name = ?, is_active = ?, updated_at = ? WHERE id = ?",
            (name, int(is_active), at, category_id),
        )

    def income_in_use(self, category_id: int) -> int:
        row = self.db.conn.execute(
            "SELECT COUNT(*) FROM income WHERE category_id = ?", (category_id,)
        ).fetchone()
        return int(row[0])

    def delete_income(self, category_id: int) -> None:
        self.db.conn.execute("DELETE FROM income_categories WHERE id = ?", (category_id,))

    # -- expense categories ---------------------------------------------------
    def list_expense(self, active_only: bool = False, expense_type: str | None = None) -> list[ExpenseCategory]:
        sql = "SELECT * FROM expense_categories WHERE 1 = 1"
        params: list = []
        if active_only:
            sql += " AND is_active = 1"
        if expense_type:
            sql += " AND expense_type = ?"
            params.append(expense_type)
        sql += " ORDER BY expense_type, name COLLATE NOCASE"
        return [self._to_expense(row) for row in self.db.conn.execute(sql, params)]

    def get_expense(self, category_id: int) -> ExpenseCategory | None:
        row = self.db.conn.execute("SELECT * FROM expense_categories WHERE id = ?", (category_id,)).fetchone()
        return self._to_expense(row) if row else None

    def find_expense_by_name(self, name: str, expense_type: str) -> ExpenseCategory | None:
        row = self.db.conn.execute(
            "SELECT * FROM expense_categories WHERE name = ? COLLATE NOCASE AND expense_type = ?",
            (name, expense_type),
        ).fetchone()
        return self._to_expense(row) if row else None

    def create_expense(self, name: str, expense_type: str, at: str) -> int:
        cur = self.db.conn.execute(
            "INSERT INTO expense_categories (name, expense_type, is_active, created_at, updated_at) "
            "VALUES (?, ?, 1, ?, ?)",
            (name, expense_type, at, at),
        )
        return int(cur.lastrowid)

    def update_expense(self, category_id: int, name: str, is_active: bool, at: str) -> None:
        self.db.conn.execute(
            "UPDATE expense_categories SET name = ?, is_active = ?, updated_at = ? WHERE id = ?",
            (name, int(is_active), at, category_id),
        )

    def expense_in_use(self, category_id: int) -> int:
        expenses = self.db.conn.execute(
            "SELECT COUNT(*) FROM expenses WHERE category_id = ?", (category_id,)
        ).fetchone()[0]
        templates = self.db.conn.execute(
            "SELECT COUNT(*) FROM recurring_expense_templates WHERE category_id = ?", (category_id,)
        ).fetchone()[0]
        return int(expenses) + int(templates)

    def delete_expense(self, category_id: int) -> None:
        self.db.conn.execute("DELETE FROM expense_categories WHERE id = ?", (category_id,))

    # -- recurring expense templates ------------------------------------------
    _TEMPLATE_SELECT = """
        SELECT t.*, c.name AS category_name,
               (SELECT COUNT(*) FROM expenses e WHERE e.recurring_template_id = t.id) AS times_generated
        FROM recurring_expense_templates t
        JOIN expense_categories c ON c.id = t.category_id
    """

    def list_templates(self, active_only: bool = False) -> list[RecurringTemplate]:
        sql = self._TEMPLATE_SELECT
        if active_only:
            sql += " WHERE t.is_active = 1"
        sql += " ORDER BY t.title COLLATE NOCASE"
        return [self._to_template(row) for row in self.db.conn.execute(sql)]

    def get_template(self, template_id: int) -> RecurringTemplate | None:
        row = self.db.conn.execute(self._TEMPLATE_SELECT + " WHERE t.id = ?", (template_id,)).fetchone()
        return self._to_template(row) if row else None

    def create_template(
        self, *, category_id: int, title: str, expected_amount: float, due_day: int, notes: str, at: str
    ) -> int:
        cur = self.db.conn.execute(
            """
            INSERT INTO recurring_expense_templates
                (category_id, title, expected_amount, due_day, notes, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (category_id, title, expected_amount, due_day, notes, at, at),
        )
        return int(cur.lastrowid)

    def update_template(
        self,
        template_id: int,
        *,
        category_id: int,
        title: str,
        expected_amount: float,
        due_day: int,
        notes: str,
        is_active: bool,
        at: str,
    ) -> None:
        self.db.conn.execute(
            """
            UPDATE recurring_expense_templates
            SET category_id = ?, title = ?, expected_amount = ?, due_day = ?, notes = ?,
                is_active = ?, updated_at = ?
            WHERE id = ?
            """,
            (category_id, title, expected_amount, due_day, notes, int(is_active), at, template_id),
        )

    def set_template_active(self, template_id: int, is_active: bool, at: str) -> None:
        self.db.conn.execute(
            "UPDATE recurring_expense_templates SET is_active = ?, updated_at = ? WHERE id = ?",
            (int(is_active), at, template_id),
        )

    def delete_template(self, template_id: int) -> None:
        self.db.conn.execute("DELETE FROM recurring_expense_templates WHERE id = ?", (template_id,))
