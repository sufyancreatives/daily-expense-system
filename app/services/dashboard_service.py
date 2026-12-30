"""Dashboard, monthly history and chart data.

Everything here is calculated from stored transactions; nothing is typed in
manually or cached in the database.
"""
from __future__ import annotations

from decimal import Decimal

from app.repositories.expense_repository import ExpenseRepository
from app.repositories.income_repository import IncomeRepository
from app.repositories.ledger_repository import LedgerRepository
from app.repositories.loan_repository import LoanRepository
from app.services.permission_service import PermissionService
from app.services.settings_service import SettingsService
from app.utils.date_helpers import Period
from app.utils.formatters import money_dec
from app.utils.validators import validate_month

ZERO = Decimal("0.00")


class DashboardService:
    def __init__(
        self,
        ledger: LedgerRepository,
        income_repo: IncomeRepository,
        expense_repo: ExpenseRepository,
        loan_repo: LoanRepository,
        settings: SettingsService,
        permissions: PermissionService,
    ):
        self.ledger = ledger
        self.income_repo = income_repo
        self.expense_repo = expense_repo
        self.loan_repo = loan_repo
        self.settings = settings
        self.permissions = permissions

    # ------------------------------------------------------------------ overview
    def get_overview(self, actor, period: Period) -> dict:
        self.permissions.require(actor, "dashboard.view")
        totals = self.ledger.totals(period.start, period.end)
        outstanding = self.ledger.outstanding(period.end)

        opening = money_dec(self.settings.get("opening_cash_balance", "0"))
        opening_date = (self.settings.get("opening_balance_date", "") or "").strip() or None
        movement = self.ledger.net_between(opening_date, period.end)
        available = opening + movement

        return {
            **totals,
            "period": period,
            "outstanding_borrowed": outstanding["borrowed"],
            "outstanding_lent": outstanding["lent"],
            "opening_balance": float(opening),
            "opening_balance_date": opening_date,
            "movement_since_opening": float(movement),
            "available_balance": float(available),
        }

    # ------------------------------------------------------------------ charts
    def trend(self, actor, period: Period, months: int = 6) -> list[dict]:
        self.permissions.require(actor, "dashboard.view")
        return [self.ledger.monthly_totals(key) for key in period.months_back(months)]

    def category_breakdown(self, actor, period: Period) -> list[dict]:
        self.permissions.require(actor, "dashboard.view")
        return self.ledger.category_breakdown(period.start, period.end)

    def recent_transactions(self, actor, period: Period, limit: int = 8) -> list[dict]:
        self.permissions.require(actor, "dashboard.view")
        items: list[dict] = []
        for record in self.income_repo.list_for_period(period.start, period.end):
            items.append(
                {
                    "date": record.received_date,
                    "description": record.title,
                    "category": record.category_name,
                    "kind": "Income",
                    "amount": record.amount,
                    "id": record.id,
                }
            )
        for record in self.expense_repo.list_for_period(period.start, period.end):
            items.append(
                {
                    "date": record.expense_date,
                    "description": record.title,
                    "category": record.category_name,
                    "kind": "Expense",
                    "amount": record.amount,
                    "id": record.id,
                }
            )
        for tx in self.loan_repo.list_transactions_for_period(period.start, period.end):
            direction = "Borrowed" if tx["loan_type"] == "borrowed" else "Lent"
            label = "Repayment made" if tx["transaction_type"] == "repayment_made" else "Repayment received"
            items.append(
                {
                    "date": tx["transaction_date"],
                    "description": f"{tx['person_name']} - {label}",
                    "category": f"Udhar ({direction})",
                    "kind": "Loan",
                    "amount": tx["amount"],
                    "id": tx["id"],
                }
            )
        items.sort(key=lambda item: (item["date"], item["id"]), reverse=True)
        return items[:limit]

    # ------------------------------------------------------------------ history
    def history(self, actor) -> list[dict]:
        self.permissions.require(actor, "dashboard.view")
        return [self.ledger.monthly_totals(month) for month in self.ledger.months_with_data()]

    def month_summary(self, actor, month_key: str) -> dict:
        self.permissions.require(actor, "dashboard.view")
        return self.ledger.monthly_totals(validate_month(month_key))
