"""Report building and export (PDF / Excel / print HTML)."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from app.config import AppPaths
from app.database import Database
from app.errors import ValidationError
from app.repositories.expense_repository import ExpenseRepository
from app.repositories.income_repository import IncomeRepository
from app.repositories.ledger_repository import LedgerRepository
from app.repositories.loan_repository import LoanRepository
from app.services import report_export
from app.services.audit_service import AuditService
from app.services.permission_service import PermissionService
from app.services.settings_service import SettingsService
from app.utils.date_helpers import Period, add_months, month_label, month_of, now_iso
from app.utils.formatters import format_datetime, format_money, format_number, format_percent, money_dec
from app.utils.validators import validate_month

ZERO = Decimal("0.00")


@dataclass
class ReportTable:
    title: str
    columns: list[str]
    rows: list[list] = field(default_factory=list)
    aligns: list[str] = field(default_factory=list)
    totals: list | None = None
    note: str | None = None


@dataclass
class ReportDocument:
    report_type: str
    title: str
    subtitle: str
    household: str
    generated_at: str
    generated_by: str
    summary: list[tuple[str, str]]
    sections: list[ReportTable]
    notes: list[str]
    period_start: str
    period_end: str


REPORTS: list[tuple[str, str]] = [
    ("income", "Income report"),
    ("fixed_expenses", "Fixed expense report"),
    ("extra_expenses", "Daily / extra expense report"),
    ("borrowed", "Borrowed money report"),
    ("lent", "Lent money report"),
    ("repayments", "Repayment history"),
    ("cash_flow", "Monthly cash-flow report"),
    ("categories", "Category-wise expense report"),
]
REPORT_LABELS = dict(REPORTS)

EXPENSE_STATUS = {"unpaid": "Unpaid", "partially_paid": "Partially paid", "paid": "Paid"}
LOAN_STATUS = {"pending": "Pending", "partially_paid": "Partially paid", "paid": "Settled"}


def _d(value) -> Decimal:
    return money_dec(value)


def _f(value: Decimal) -> float:
    return float(value)


def _loan_status(repaid: Decimal, original: Decimal) -> str:
    if repaid <= ZERO:
        return "pending"
    if repaid < original:
        return "partially_paid"
    return "paid"


def _months_in_range(start: str, end: str) -> list[str]:
    cursor = month_of(start)
    last = month_of(end)
    months: list[str] = []
    while cursor <= last and len(months) < 240:
        months.append(cursor)
        cursor = add_months(cursor, 1)
    return months


class ReportService:
    def __init__(
        self,
        db: Database,
        paths: AppPaths,
        ledger: LedgerRepository,
        income_repo: IncomeRepository,
        expense_repo: ExpenseRepository,
        loan_repo: LoanRepository,
        settings: SettingsService,
        audit: AuditService,
        permissions: PermissionService,
    ):
        self.db = db
        self.paths = paths
        self.ledger = ledger
        self.income_repo = income_repo
        self.expense_repo = expense_repo
        self.loan_repo = loan_repo
        self.settings = settings
        self.audit = audit
        self.permissions = permissions

    @staticmethod
    def available_reports() -> list[tuple[str, str]]:
        return list(REPORTS)

    # ------------------------------------------------------------------ builder
    def build_report(self, actor, report_type: str, period: Period) -> ReportDocument:
        self.permissions.require(actor, "reports.view")
        if report_type not in REPORT_LABELS:
            raise ValidationError("Choose a valid report type.")
        title = REPORT_LABELS[report_type]
        totals = self.ledger.totals(period.start, period.end)

        builders = {
            "income": self._build_income,
            "fixed_expenses": self._build_fixed_expenses,
            "extra_expenses": self._build_extra_expenses,
            "borrowed": lambda a, p, t: self._build_loans(a, p, "borrowed"),
            "lent": lambda a, p, t: self._build_loans(a, p, "lent"),
            "repayments": self._build_repayments,
            "cash_flow": self._build_cash_flow,
            "categories": self._build_categories,
        }
        summary, sections, notes = builders[report_type](actor, period, totals)
        return ReportDocument(
            report_type=report_type,
            title=title,
            subtitle=period.label,
            household=self.settings.get("household_name", "My Household"),
            generated_at=format_datetime(now_iso()),
            generated_by=actor.username,
            summary=summary,
            sections=sections,
            notes=notes,
            period_start=period.start,
            period_end=period.end,
        )

    # ------------------------------------------------------------------ reports
    def _build_income(self, actor, period: Period, totals: dict):
        income = self.ledger.income_summary(period.start, period.end)
        records = self.income_repo.list_for_period(period.start, period.end)
        rows = [
            [r.received_date, r.title, r.category_name, r.income_type.capitalize(), r.description, r.amount]
            for r in records
        ]
        by_category = self.ledger.income_by_category(period.start, period.end)
        sections = [
            ReportTable(
                title="Income records",
                columns=["Date", "Source", "Category", "Type", "Description", "Amount (Rs.)"],
                rows=rows,
                aligns=["left"] * 5 + ["right"],
                totals=["Total", "", "", "", "", income["total"]] if rows else None,
            ),
            ReportTable(
                title="Income by category",
                columns=["Category", "Entries", "Amount (Rs.)"],
                rows=[[item["name"], item["count"], item["amount"]] for item in by_category],
                aligns=["left", "right", "right"],
                totals=["Total", income["count"], income["total"]] if by_category else None,
            ),
        ]
        summary = [
            ("Regular income", format_money(income["regular"])),
            ("Extra income", format_money(income["extra"])),
            ("Total income", format_money(income["total"])),
            ("Income entries", str(income["count"])),
        ]
        notes = [
            "Total income = regular income received + extra income received in the selected period.",
            "Borrowed money and money repaid to you are not income and are excluded from this report.",
        ]
        return summary, sections, notes

    def _build_fixed_expenses(self, actor, period: Period, totals: dict):
        records = self.expense_repo.list_for_period(period.start, period.end, expense_type="fixed")
        rows = []
        payment_rows: list[list] = []
        billed = ZERO
        paid = ZERO
        for record in records:
            amount = _d(record.amount)
            paid_amount = _d(record.paid_amount)
            billed += amount
            paid += paid_amount
            rows.append(
                [
                    record.expense_date,
                    record.due_date or "-",
                    record.title,
                    record.category_name,
                    EXPENSE_STATUS.get(record.status, record.status),
                    _f(amount),
                    _f(paid_amount),
                    _f(amount - paid_amount),
                ]
            )
            for payment in self.expense_repo.list_payments(record.id):
                payment_rows.append(
                    [
                        payment.payment_date,
                        record.title,
                        record.category_name,
                        payment.payment_method or "-",
                        payment.amount,
                    ]
                )
        payment_rows.sort(key=lambda item: item[0], reverse=True)
        payments_total = sum((_d(row[4]) for row in payment_rows), ZERO)
        summary = [
            ("Fixed bills in period", str(len(records))),
            ("Billed amount", format_money(billed)),
            ("Actually paid", format_money(paid)),
            ("Still unpaid", format_money(billed - paid)),
        ]
        sections = [
            ReportTable(
                title="Fixed expense bills",
                columns=[
                    "Expense date", "Due date", "Title", "Category", "Status",
                    "Bill (Rs.)", "Paid (Rs.)", "Outstanding (Rs.)",
                ],
                rows=rows,
                aligns=["left"] * 5 + ["right"] * 3,
                totals=(
                    ["Total", "", "", "", "", _f(billed), _f(paid), _f(billed - paid)] if rows else None
                ),
            ),
            ReportTable(
                title="Payments recorded against these bills",
                columns=["Payment date", "Expense", "Category", "Method", "Amount (Rs.)"],
                rows=payment_rows,
                aligns=["left"] * 4 + ["right"],
                totals=["Total", "", "", "", _f(payments_total)] if payment_rows else None,
                note="Payments are listed with the date each payment was actually made.",
            ),
        ]
        notes = [
            "Fixed expenses count as household expenses only to the extent they have actually been paid.",
            "A partially paid bill contributes its paid amount to expenses; the unpaid part is shown as outstanding.",
        ]
        return summary, sections, notes

    def _build_extra_expenses(self, actor, period: Period, totals: dict):
        records = self.expense_repo.list_for_period(period.start, period.end, expense_type="extra")
        total = sum((_d(r.amount) for r in records), ZERO)
        rows = [
            [
                r.expense_date,
                r.title,
                r.category_name,
                r.payment_method or "-",
                r.description,
                r.amount,
            ]
            for r in records
        ]
        average = (total / len(records)) if records else ZERO
        summary = [
            ("Total extra expenses", format_money(total)),
            ("Entries", str(len(records))),
            ("Average per entry", format_money(average)),
            ("Largest entry", format_money(max((_d(r.amount) for r in records), default=ZERO))),
        ]
        sections = [
            ReportTable(
                title="Daily / extra expense records",
                columns=["Date", "Description", "Category", "Payment method", "Notes", "Amount (Rs.)"],
                rows=rows,
                aligns=["left"] * 5 + ["right"],
                totals=["Total", "", "", "", "", _f(total)] if rows else None,
            )
        ]
        notes = ["Daily / extra expenses are treated as paid on their transaction date."]
        return summary, sections, notes

    def _build_loans(self, actor, period: Period, loan_type: str):
        borrowed = loan_type == "borrowed"
        type_label = "Borrowed" if borrowed else "Lent"
        all_as_of = [item for item in self.ledger.outstanding_by_loan(period.end) if item["loan_type"] == loan_type]
        rows = []
        original_total = ZERO
        repaid_total = ZERO
        outstanding_total = ZERO
        active_count = 0
        for item in all_as_of:
            original = _d(item["original_amount"])
            repaid = _d(item["repaid_to_date"])
            outstanding = _d(item["outstanding"])
            original_total += original
            repaid_total += repaid
            outstanding_total += outstanding
            if outstanding > ZERO:
                active_count += 1
            rows.append(
                [
                    item["loan_date"],
                    item["person_name"],
                    item["contact_number"] or "-",
                    _f(original),
                    _f(repaid),
                    _f(outstanding),
                    LOAN_STATUS.get(_loan_status(repaid, original), "Pending"),
                ]
            )
        new_principal = sum(
            (_d(item["original_amount"]) for item in all_as_of if period.contains(item["loan_date"])), ZERO
        )
        transactions = [
            tx
            for tx in self.loan_repo.list_transactions_for_period(period.start, period.end)
            if tx["loan_type"] == loan_type
        ]
        flow_total = sum((_d(tx["amount"]) for tx in transactions), ZERO)
        tx_rows = [
            [tx["transaction_date"], tx["person_name"], tx["notes"] or "-", tx["amount"], tx["created_by_name"]]
            for tx in transactions
        ]
        direction_word = "Repaid" if borrowed else "Received back"
        summary = [
            (f"New {loan_type} this period", format_money(new_principal)),
            (f"Outstanding {loan_type} (period end)", format_money(outstanding_total)),
            (f"{direction_word} this period", format_money(flow_total)),
            (f"{type_label} loans still open", str(active_count)),
        ]
        sections = [
            ReportTable(
                title=f"{type_label} loans as of {period.end}",
                columns=["Loan date", "Person", "Contact", "Original (Rs.)", "Repaid (Rs.)", "Outstanding (Rs.)", "Status"],
                rows=rows,
                aligns=["left", "left", "left", "right", "right", "right", "left"],
                totals=(
                    ["Total", "", "", _f(original_total), _f(repaid_total), _f(outstanding_total), ""]
                    if rows
                    else None
                ),
            ),
            ReportTable(
                title=f"{'Repayments made' if borrowed else 'Repayments received'} in this period",
                columns=["Date", "Person", "Notes", "Amount (Rs.)", "Recorded by"],
                rows=tx_rows,
                aligns=["left", "left", "left", "right", "left"],
                totals=["Total", "", "", _f(flow_total), ""] if tx_rows else None,
            ),
        ]
        if borrowed:
            notes = [
                "Borrowed money is a liability, not income. Receiving a loan does not increase household income.",
                "Repaying borrowed money is a cash outflow, not a household purchase expense.",
                "Outstanding borrowed balance = original borrowed amounts - repayments made.",
            ]
        else:
            notes = [
                "Lent money is a receivable (asset), not a household expense.",
                "Money received back reduces the amount others owe you; it is not counted as income.",
                "Outstanding lent balance = original lent amounts - repayments received.",
            ]
        return summary, sections, notes

    def _build_repayments(self, actor, period: Period, totals: dict):
        transactions = self.loan_repo.list_transactions_for_period(period.start, period.end)
        made = [tx for tx in transactions if tx["transaction_type"] == "repayment_made"]
        received = [tx for tx in transactions if tx["transaction_type"] == "repayment_received"]
        made_total = sum((_d(tx["amount"]) for tx in made), ZERO)
        received_total = sum((_d(tx["amount"]) for tx in received), ZERO)

        def rows_for(items):
            return [
                [tx["transaction_date"], tx["person_name"], tx["amount"], tx["notes"] or "-", tx["created_by_name"]]
                for tx in items
            ]

        summary = [
            ("Repayments made (borrowed)", format_money(made_total)),
            ("Repayments received (lent)", format_money(received_total)),
            ("Net loan cash flow", format_money(received_total - made_total)),
            ("Repayment entries", str(len(transactions))),
        ]
        sections = [
            ReportTable(
                title="Repayments made - borrowed money",
                columns=["Date", "Person", "Amount (Rs.)", "Notes", "Recorded by"],
                rows=rows_for(made),
                aligns=["left", "left", "right", "left", "left"],
                totals=["Total", "", _f(made_total), "", ""] if made else None,
            ),
            ReportTable(
                title="Repayments received - lent money",
                columns=["Date", "Person", "Amount (Rs.)", "Notes", "Recorded by"],
                rows=rows_for(received),
                aligns=["left", "left", "right", "left", "left"],
                totals=["Total", "", _f(received_total), "", ""] if received else None,
            ),
        ]
        notes = [
            "Repayments made reduce the borrowed balance and are cash outflows.",
            "Repayments received reduce the lent balance and are cash inflows (not income).",
        ]
        return summary, sections, notes

    def _build_cash_flow(self, actor, period: Period, totals: dict):
        income_total = _d(totals["income_total"])
        fixed_paid = _d(totals["fixed_paid"])
        extra = _d(totals["extra_total"])
        made = _d(totals["loan_repaid_made"])
        received = _d(totals["loan_received"])
        net = income_total + received - fixed_paid - extra - made
        household_surplus = income_total - fixed_paid - extra

        statement_rows = [
            ["Income received", _f(income_total)],
            ["Repayments received (lent money)", _f(received)],
            ["Fixed expenses paid", _f(-fixed_paid)],
            ["Daily / extra expenses", _f(-extra)],
            ["Repayments made (borrowed money)", _f(-made)],
            ["Net household cash flow", _f(net)],
        ]
        sections = [
            ReportTable(
                title="Cash-flow statement",
                columns=["Line", "Amount (Rs.)"],
                rows=statement_rows[:5],
                aligns=["left", "right"],
                totals=["Net household cash flow", _f(net)],
                note="Outflows are shown as negative amounts.",
            )
        ]
        months = _months_in_range(period.start, period.end)
        if len(months) > 1:
            month_rows = []
            sums = {"income_total": ZERO, "fixed_paid": ZERO, "extra_total": ZERO,
                    "made": ZERO, "received": ZERO, "net": ZERO}
            for key in months:
                data = self.ledger.monthly_totals(key)
                sums["income_total"] += _d(data["income_total"])
                sums["fixed_paid"] += _d(data["fixed_paid"])
                sums["extra_total"] += _d(data["extra_total"])
                sums["made"] += _d(data["loan_repaid_made"])
                sums["received"] += _d(data["loan_received"])
                sums["net"] += _d(data["net_cash_flow"])
                month_rows.append(
                    [
                        month_label(key),
                        data["income_total"],
                        data["fixed_paid"],
                        data["extra_total"],
                        data["loan_repaid_made"],
                        data["loan_received"],
                        data["net_cash_flow"],
                    ]
                )
            sections.append(
                ReportTable(
                    title="Month-by-month overview",
                    columns=[
                        "Month", "Income (Rs.)", "Fixed paid (Rs.)", "Extra (Rs.)",
                        "Repayments made (Rs.)", "Repayments received (Rs.)", "Net cash flow (Rs.)",
                    ],
                    rows=month_rows,
                    aligns=["left"] + ["right"] * 6,
                    totals=[
                        "Total", _f(sums["income_total"]), _f(sums["fixed_paid"]), _f(sums["extra_total"]),
                        _f(sums["made"]), _f(sums["received"]), _f(sums["net"]),
                    ],
                )
            )
        summary = [
            ("Net household cash flow", format_money(net)),
            ("Household surplus", format_money(household_surplus)),
            ("Total income", format_money(income_total)),
            ("Fixed expenses paid", format_money(fixed_paid)),
            ("Extra expenses", format_money(extra)),
            ("Loan repayments (made / received)", f"{format_money(made)} / {format_money(received)}"),
        ]
        notes = [
            "Net household cash flow = total income + loan repayment inflow - fixed expenses paid - extra expenses - loan repayment outflow.",
            "Net cash flow is not the same as savings: it includes loan repayments and excludes any opening balance.",
            f"Household surplus (income - fixed expenses paid - extra expenses) for the period: {format_money(household_surplus)}.",
            "Borrowed and lent principal amounts are excluded: borrowed money is a liability and lent money is a receivable.",
        ]
        return summary, sections, notes

    def _build_categories(self, actor, period: Period, totals: dict):
        breakdown = self.ledger.category_breakdown(period.start, period.end)
        total = sum((_d(item["amount"]) for item in breakdown), ZERO)
        rows = [
            [
                item["name"],
                "Fixed" if item["expense_type"] == "fixed" else "Extra",
                item["amount"],
                format_percent(item["amount"], total),
            ]
            for item in breakdown
        ]
        summary = [
            ("Total expenses", format_money(total)),
            ("Categories used", str(len(breakdown))),
            ("Largest category", f"{breakdown[0]['name']} ({format_money(breakdown[0]['amount'])})" if breakdown else "-"),
            ("Fixed paid / Extra", f"{format_money(totals['fixed_paid'])} / {format_money(totals['extra_total'])}"),
        ]
        sections = [
            ReportTable(
                title="Expenses by category",
                columns=["Category", "Type", "Amount (Rs.)", "Share"],
                rows=rows,
                aligns=["left", "left", "right", "right"],
                totals=["Total", "", _f(total), "100%"] if rows else None,
            )
        ]
        notes = [
            "Fixed categories show the amounts actually paid against fixed bills; extra categories show recorded daily expenses.",
            "Shares are rounded to the nearest whole percent.",
        ]
        return summary, sections, notes

    # ------------------------------------------------------------------ exports
    def _export(self, actor, doc: ReportDocument, fmt: str, target_dir: Path | None = None) -> Path:
        self.permissions.require(actor, "reports.export")
        if fmt == "pdf":
            directory = target_dir or self.paths.pdf_dir
            extension = ".pdf"
        else:
            directory = target_dir or self.paths.excel_dir
            extension = ".xlsx"
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = now_iso().replace("-", "").replace(":", "").replace("T", "_")
        filename = f"{doc.report_type}_{doc.period_start}_{doc.period_end}_{stamp}{extension}"
        path = directory / filename
        counter = 2
        while path.exists():
            path = directory / f"{doc.report_type}_{doc.period_start}_{doc.period_end}_{stamp}_{counter}{extension}"
            counter += 1
        if fmt == "pdf":
            report_export.write_pdf(doc, path)
        else:
            report_export.write_excel(doc, path)
        with self.db.transaction():
            self.audit.log(
                "report.exported",
                actor_id=actor.id,
                entity_type="report",
                new={
                    "format": fmt,
                    "report": doc.report_type,
                    "period": doc.subtitle,
                    "file": path.name,
                },
            )
        return path

    def export_pdf(self, actor, doc: ReportDocument, target_dir: Path | None = None) -> Path:
        return self._export(actor, doc, "pdf", target_dir)

    def export_excel(self, actor, doc: ReportDocument, target_dir: Path | None = None) -> Path:
        return self._export(actor, doc, "excel", target_dir)

    @staticmethod
    def preview_html(doc: ReportDocument) -> str:
        return report_export.render_html(doc)
