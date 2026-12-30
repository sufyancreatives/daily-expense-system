"""Loan and loan repayment queries."""
from __future__ import annotations

import sqlite3

from app.database import Database
from app.models.loan import Loan, LoanTransaction

_LOAN_SELECT = """
    SELECT l.*, u.username AS created_by_name,
           COALESCE((
               SELECT SUM(t.amount) FROM loan_transactions t
               WHERE t.loan_id = l.id AND t.deleted_at IS NULL
           ), 0) AS repaid_amount
    FROM loans l
    JOIN users u ON u.id = l.created_by
"""

_TX_SELECT = """
    SELECT t.*, u.username AS created_by_name
    FROM loan_transactions t
    JOIN users u ON u.id = t.created_by
"""

_LOAN_WRITABLE = {
    "person_name",
    "contact_number",
    "loan_type",
    "original_amount",
    "loan_date",
    "description",
    "status",
    "updated_at",
}

_TX_WRITABLE = {"amount", "transaction_date", "notes"}


class LoanRepository:
    def __init__(self, db: Database):
        self.db = db

    @staticmethod
    def _to_loan(row: sqlite3.Row) -> Loan:
        original = float(row["original_amount"] or 0)
        repaid = round(float(row["repaid_amount"] or 0), 2)
        return Loan(
            id=row["id"],
            person_name=row["person_name"],
            contact_number=row["contact_number"],
            loan_type=row["loan_type"],
            original_amount=row["original_amount"],
            loan_date=row["loan_date"],
            description=row["description"],
            status=row["status"],
            created_by=row["created_by"],
            created_by_name=row["created_by_name"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            repaid_amount=repaid,
            outstanding=round(max(0.0, original - repaid), 2),
        )

    @staticmethod
    def _to_transaction(row: sqlite3.Row) -> LoanTransaction:
        return LoanTransaction(
            id=row["id"],
            loan_id=row["loan_id"],
            transaction_type=row["transaction_type"],
            amount=row["amount"],
            transaction_date=row["transaction_date"],
            notes=row["notes"],
            created_by=row["created_by"],
            created_by_name=row["created_by_name"],
            created_at=row["created_at"],
        )

    # -- loans ----------------------------------------------------------------
    def create_loan(self, data: dict) -> int:
        cur = self.db.conn.execute(
            """
            INSERT INTO loans (person_name, contact_number, loan_type, original_amount,
                               loan_date, description, status, created_by, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["person_name"],
                data.get("contact_number"),
                data["loan_type"],
                data["original_amount"],
                data["loan_date"],
                data.get("description", ""),
                data.get("status", "pending"),
                data["created_by"],
                data["created_at"],
                data["updated_at"],
            ),
        )
        return int(cur.lastrowid)

    def update_loan(self, loan_id: int, **fields) -> None:
        clean = {key: value for key, value in fields.items() if key in _LOAN_WRITABLE}
        if not clean:
            return
        assignments = ", ".join(f"{key} = ?" for key in clean)
        self.db.conn.execute(
            f"UPDATE loans SET {assignments} WHERE id = ? AND deleted_at IS NULL",
            [*clean.values(), loan_id],
        )

    def soft_delete_loan(self, loan_id: int, user_id: int, at: str) -> None:
        self.db.conn.execute(
            "UPDATE loans SET deleted_at = ?, deleted_by = ?, updated_at = ? "
            "WHERE id = ? AND deleted_at IS NULL",
            (at, user_id, at, loan_id),
        )
        self.db.conn.execute(
            "UPDATE loan_transactions SET deleted_at = ?, deleted_by = ? "
            "WHERE loan_id = ? AND deleted_at IS NULL",
            (at, user_id, loan_id),
        )

    def get_loan(self, loan_id: int) -> Loan | None:
        row = self.db.conn.execute(
            _LOAN_SELECT + " WHERE l.id = ? AND l.deleted_at IS NULL", (loan_id,)
        ).fetchone()
        return self._to_loan(row) if row else None

    def list_loans(
        self, loan_type: str | None = None, search: str | None = None, settled: bool | None = None
    ) -> list[Loan]:
        sql = _LOAN_SELECT + " WHERE l.deleted_at IS NULL"
        params: list = []
        if loan_type:
            sql += " AND l.loan_type = ?"
            params.append(loan_type)
        if search and search.strip():
            like = f"%{search.strip()}%"
            sql += " AND (l.person_name LIKE ? OR l.description LIKE ? OR COALESCE(l.contact_number,'') LIKE ?)"
            params += [like, like, like]
        if settled is True:
            sql += " AND l.status = 'paid'"
        elif settled is False:
            sql += " AND l.status <> 'paid'"
        sql += " ORDER BY l.loan_date DESC, l.id DESC"
        return [self._to_loan(row) for row in self.db.conn.execute(sql, params)]

    # -- repayments -----------------------------------------------------------
    def insert_transaction(self, data: dict) -> int:
        cur = self.db.conn.execute(
            """
            INSERT INTO loan_transactions (loan_id, transaction_type, amount, transaction_date,
                                           notes, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["loan_id"],
                data["transaction_type"],
                data["amount"],
                data["transaction_date"],
                data.get("notes", ""),
                data["created_by"],
                data["created_at"],
            ),
        )
        return int(cur.lastrowid)

    def update_transaction(self, transaction_id: int, **fields) -> None:
        clean = {key: value for key, value in fields.items() if key in _TX_WRITABLE}
        if not clean:
            return
        assignments = ", ".join(f"{key} = ?" for key in clean)
        self.db.conn.execute(
            f"UPDATE loan_transactions SET {assignments} WHERE id = ? AND deleted_at IS NULL",
            [*clean.values(), transaction_id],
        )

    def soft_delete_transaction(self, transaction_id: int, user_id: int, at: str) -> None:
        self.db.conn.execute(
            "UPDATE loan_transactions SET deleted_at = ?, deleted_by = ? "
            "WHERE id = ? AND deleted_at IS NULL",
            (at, user_id, transaction_id),
        )

    def get_transaction(self, transaction_id: int) -> LoanTransaction | None:
        row = self.db.conn.execute(
            _TX_SELECT + " WHERE t.id = ? AND t.deleted_at IS NULL", (transaction_id,)
        ).fetchone()
        return self._to_transaction(row) if row else None

    def list_transactions(self, loan_id: int) -> list[LoanTransaction]:
        rows = self.db.conn.execute(
            _TX_SELECT + " WHERE t.loan_id = ? AND t.deleted_at IS NULL "
            "ORDER BY t.transaction_date DESC, t.id DESC",
            (loan_id,),
        ).fetchall()
        return [self._to_transaction(row) for row in rows]

    def list_transactions_for_period(self, start: str, end: str) -> list[dict]:
        """Repayments in a period with their loan's person and direction."""
        rows = self.db.conn.execute(
            """
            SELECT t.*, u.username AS created_by_name, l.person_name, l.loan_type
            FROM loan_transactions t
            JOIN loans l ON l.id = t.loan_id
            JOIN users u ON u.id = t.created_by
            WHERE t.deleted_at IS NULL AND l.deleted_at IS NULL
              AND t.transaction_date BETWEEN ? AND ?
            ORDER BY t.transaction_date DESC, t.id DESC
            """,
            (start, end),
        ).fetchall()
        return [dict(row) for row in rows]
