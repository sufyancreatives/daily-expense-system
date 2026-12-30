"""Read-only financial aggregates shared by dashboard, history and reports.

Attribution rule (single source of truth for every monthly figure):

* income belongs to the month of ``received_date``;
* extra expenses belong to the month of ``expense_date``;
* fixed expenses count by the month of the bill's ``expense_date`` and only
  the amount actually paid (``paid_amount``) is treated as an expense;
* loan repayments belong to the month of ``transaction_date``;
* borrowed principal is a liability and lent principal is a receivable: neither
  is ever counted as income or as a household expense.

All amounts are computed with :class:`~decimal.Decimal` and returned as floats
rounded to two decimal places.
"""
from __future__ import annotations

from decimal import Decimal

from app.database import Database
from app.utils.date_helpers import month_end, month_start
from app.utils.formatters import money_dec, to_decimal

ZERO = Decimal("0.00")


def _d(value) -> Decimal:
    return money_dec(value)


def _f(value: Decimal) -> float:
    return float(to_decimal(value))


class LedgerRepository:
    def __init__(self, db: Database):
        self.db = db

    # -- income ---------------------------------------------------------------
    def income_summary(self, start: str, end: str) -> dict:
        row = self.db.conn.execute(
            """
            SELECT COALESCE(SUM(CASE WHEN income_type = 'regular' THEN amount ELSE 0 END), 0) AS regular,
                   COALESCE(SUM(CASE WHEN income_type = 'extra' THEN amount ELSE 0 END), 0) AS extra,
                   COUNT(*) AS count
            FROM income
            WHERE deleted_at IS NULL AND received_date BETWEEN ? AND ?
            """,
            (start, end),
        ).fetchone()
        regular = _d(row["regular"])
        extra = _d(row["extra"])
        return {
            "regular": _f(regular),
            "extra": _f(extra),
            "total": _f(regular + extra),
            "count": int(row["count"]),
        }

    def income_by_category(self, start: str, end: str) -> list[dict]:
        rows = self.db.conn.execute(
            """
            SELECT c.name AS name, SUM(i.amount) AS amount, COUNT(*) AS count
            FROM income i JOIN income_categories c ON c.id = i.category_id
            WHERE i.deleted_at IS NULL AND i.received_date BETWEEN ? AND ?
            GROUP BY i.category_id
            ORDER BY SUM(i.amount) DESC
            """,
            (start, end),
        ).fetchall()
        return [{"name": r["name"], "amount": _f(_d(r["amount"])), "count": int(r["count"])} for r in rows]

    # -- expenses -------------------------------------------------------------
    def expense_summary(self, start: str, end: str) -> dict:
        fixed = self.db.conn.execute(
            """
            SELECT COALESCE(SUM(amount), 0) AS billed, COALESCE(SUM(paid_amount), 0) AS paid,
                   COUNT(*) AS count
            FROM expenses
            WHERE deleted_at IS NULL AND expense_type = 'fixed' AND expense_date BETWEEN ? AND ?
            """,
            (start, end),
        ).fetchone()
        extra = self.db.conn.execute(
            """
            SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count
            FROM expenses
            WHERE deleted_at IS NULL AND expense_type = 'extra' AND expense_date BETWEEN ? AND ?
            """,
            (start, end),
        ).fetchone()
        fixed_billed = _d(fixed["billed"])
        fixed_paid = _d(fixed["paid"])
        extra_total = _d(extra["total"])
        return {
            "fixed_billed": _f(fixed_billed),
            "fixed_paid": _f(fixed_paid),
            "fixed_unpaid": _f(fixed_billed - fixed_paid),
            "fixed_count": int(fixed["count"]),
            "extra_total": _f(extra_total),
            "extra_count": int(extra["count"]),
            "total_paid": _f(fixed_paid + extra_total),
            "total_count": int(fixed["count"]) + int(extra["count"]),
        }

    def category_breakdown(self, start: str, end: str) -> list[dict]:
        """Expense totals per category for the range (fixed = paid amount)."""
        buckets: dict[tuple[str, str], Decimal] = {}
        fixed_rows = self.db.conn.execute(
            """
            SELECT c.name AS name, SUM(e.paid_amount) AS amount
            FROM expenses e JOIN expense_categories c ON c.id = e.category_id
            WHERE e.deleted_at IS NULL AND e.expense_type = 'fixed'
              AND e.paid_amount > 0 AND e.expense_date BETWEEN ? AND ?
            GROUP BY e.category_id
            """,
            (start, end),
        ).fetchall()
        for row in fixed_rows:
            key = (row["name"], "fixed")
            buckets[key] = buckets.get(key, ZERO) + _d(row["amount"])
        extra_rows = self.db.conn.execute(
            """
            SELECT c.name AS name, SUM(e.amount) AS amount
            FROM expenses e JOIN expense_categories c ON c.id = e.category_id
            WHERE e.deleted_at IS NULL AND e.expense_type = 'extra' AND e.expense_date BETWEEN ? AND ?
            GROUP BY e.category_id
            """,
            (start, end),
        ).fetchall()
        for row in extra_rows:
            key = (row["name"], "extra")
            buckets[key] = buckets.get(key, ZERO) + _d(row["amount"])
        result = [
            {"name": name, "expense_type": etype, "amount": _f(amount)}
            for (name, etype), amount in buckets.items()
            if amount > 0
        ]
        result.sort(key=lambda item: (-item["amount"], item["name"].lower()))
        return result

    # -- loans ----------------------------------------------------------------
    def loan_flow(self, start: str, end: str) -> dict:
        row = self.db.conn.execute(
            """
            SELECT COALESCE(SUM(CASE WHEN transaction_type = 'repayment_made' THEN amount ELSE 0 END), 0) AS made,
                   COALESCE(SUM(CASE WHEN transaction_type = 'repayment_received' THEN amount ELSE 0 END), 0) AS received,
                   COUNT(*) AS count
            FROM loan_transactions
            WHERE deleted_at IS NULL AND transaction_date BETWEEN ? AND ?
            """,
            (start, end),
        ).fetchone()
        return {"made": _f(_d(row["made"])), "received": _f(_d(row["received"])), "count": int(row["count"])}

    def outstanding(self, as_of: str) -> dict:
        """Outstanding borrowed (liability) and lent (receivable) as of a date."""
        result: dict[str, Decimal] = {}
        for loan_type in ("borrowed", "lent"):
            principal_row = self.db.conn.execute(
                """
                SELECT COALESCE(SUM(original_amount), 0) AS total FROM loans
                WHERE deleted_at IS NULL AND loan_type = ? AND loan_date <= ?
                """,
                (loan_type, as_of),
            ).fetchone()
            repaid_row = self.db.conn.execute(
                """
                SELECT COALESCE(SUM(t.amount), 0) AS total
                FROM loan_transactions t JOIN loans l ON l.id = t.loan_id
                WHERE t.deleted_at IS NULL AND l.deleted_at IS NULL
                  AND l.loan_type = ? AND t.transaction_date <= ?
                """,
                (loan_type, as_of),
            ).fetchone()
            outstanding = _d(principal_row["total"]) - _d(repaid_row["total"])
            result[loan_type] = max(ZERO, outstanding)
        return {"borrowed": _f(result["borrowed"]), "lent": _f(result["lent"])}

    def outstanding_by_loan(self, as_of: str) -> list[dict]:
        """Per-loan receivable / liability as of a date (for reports)."""
        rows = self.db.conn.execute(
            """
            SELECT l.id, l.person_name, l.contact_number, l.loan_type, l.original_amount,
                   l.loan_date, l.description, l.status,
                   COALESCE((
                       SELECT SUM(t.amount) FROM loan_transactions t
                       WHERE t.loan_id = l.id AND t.deleted_at IS NULL AND t.transaction_date <= ?
                   ), 0) AS repaid_to_date
            FROM loans l
            WHERE l.deleted_at IS NULL AND l.loan_date <= ?
            ORDER BY l.loan_date, l.id
            """,
            (as_of, as_of),
        ).fetchall()
        result = []
        for row in rows:
            original = _d(row["original_amount"])
            repaid = _d(row["repaid_to_date"])
            outstanding = max(ZERO, original - repaid)
            if outstanding <= 0 and row["loan_type"] not in ("borrowed", "lent"):
                continue
            result.append(
                {
                    "id": row["id"],
                    "person_name": row["person_name"],
                    "contact_number": row["contact_number"],
                    "loan_type": row["loan_type"],
                    "original_amount": _f(original),
                    "loan_date": row["loan_date"],
                    "description": row["description"],
                    "repaid_to_date": _f(repaid),
                    "outstanding": _f(outstanding),
                }
            )
        return result

    # -- combined totals ------------------------------------------------------
    def totals(self, start: str, end: str) -> dict:
        """All cash-flow figures for an inclusive date range."""
        income = self.income_summary(start, end)
        expenses = self.expense_summary(start, end)
        loans = self.loan_flow(start, end)

        income_total = _d(income["total"])
        fixed_paid = _d(expenses["fixed_paid"])
        extra_total = _d(expenses["extra_total"])
        made = _d(loans["made"])
        received = _d(loans["received"])

        household_surplus = income_total - fixed_paid - extra_total
        net_cash_flow = income_total + received - fixed_paid - extra_total - made
        return {
            "start": start,
            "end": end,
            "income_regular": income["regular"],
            "income_extra": income["extra"],
            "income_total": _f(income_total),
            "income_count": income["count"],
            "fixed_billed": expenses["fixed_billed"],
            "fixed_paid": _f(fixed_paid),
            "fixed_unpaid": expenses["fixed_unpaid"],
            "fixed_count": expenses["fixed_count"],
            "extra_total": _f(extra_total),
            "extra_count": expenses["extra_count"],
            "expense_total": _f(fixed_paid + extra_total),
            "expense_count": expenses["total_count"],
            "loan_repaid_made": _f(made),
            "loan_received": _f(received),
            "loan_tx_count": loans["count"],
            "household_surplus": _f(household_surplus),
            "net_cash_flow": _f(net_cash_flow),
            "tx_count": income["count"] + expenses["total_count"] + loans["count"],
        }

    def net_between(self, start: str | None, end: str) -> Decimal:
        """Cumulative net cash flow for all records dated in (start, end]."""
        conditions_start = start or "0000-01-01"
        income = self.db.conn.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM income WHERE deleted_at IS NULL "
            "AND received_date > ? AND received_date <= ?",
            (conditions_start, end),
        ).fetchone()[0]
        fixed_paid = self.db.conn.execute(
            "SELECT COALESCE(SUM(paid_amount), 0) FROM expenses WHERE deleted_at IS NULL "
            "AND expense_type = 'fixed' AND expense_date > ? AND expense_date <= ?",
            (conditions_start, end),
        ).fetchone()[0]
        extra = self.db.conn.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE deleted_at IS NULL "
            "AND expense_type = 'extra' AND expense_date > ? AND expense_date <= ?",
            (conditions_start, end),
        ).fetchone()[0]
        flow = self.db.conn.execute(
            """
            SELECT COALESCE(SUM(CASE WHEN transaction_type = 'repayment_received' THEN amount
                                     WHEN transaction_type = 'repayment_made' THEN -amount ELSE 0 END), 0)
            FROM loan_transactions
            WHERE deleted_at IS NULL AND transaction_date > ? AND transaction_date <= ?
            """,
            (conditions_start, end),
        ).fetchone()[0]
        return _d(income) - _d(fixed_paid) - _d(extra) + _d(flow)

    def monthly_totals(self, month_key: str) -> dict:
        data = self.totals(month_start(month_key), month_end(month_key))
        data["month"] = month_key
        return data

    def months_with_data(self) -> list[str]:
        rows = self.db.conn.execute(
            """
            SELECT DISTINCT substr(d, 1, 7) AS month FROM (
                SELECT received_date AS d FROM income WHERE deleted_at IS NULL
                UNION ALL
                SELECT expense_date AS d FROM expenses WHERE deleted_at IS NULL
                UNION ALL
                SELECT transaction_date AS d FROM loan_transactions WHERE deleted_at IS NULL
                UNION ALL
                SELECT loan_date AS d FROM loans WHERE deleted_at IS NULL
            ) WHERE d IS NOT NULL AND d <> ''
            ORDER BY month DESC
            """
        ).fetchall()
        return [row["month"] for row in rows if row["month"]]
