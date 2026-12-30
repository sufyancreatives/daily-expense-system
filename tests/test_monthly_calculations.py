"""Dashboard, cash-flow, history, reports and export tests."""
from __future__ import annotations

import pytest
from openpyxl import load_workbook

from app.errors import PermissionDeniedError
from app.utils.date_helpers import Period, add_months, current_month
from conftest import (
    ACCOUNTANT_PASSWORD,
    ADMIN_PASSWORD,
    VIEWER_PASSWORD,
    add_expense,
    add_income,
    add_loan,
    expense_category_id,
    make_user,
    switch_login,
)

DEC = Period.for_month("2026-12")


def seed_december(ctx, actor):
    """A complete December 2026 scenario used by several tests."""
    add_income(ctx, actor, title="Monthly salary", amount=40000, income_type="regular", date="2026-12-01")
    add_income(ctx, actor, title="Side work", amount=5000, income_type="extra", date="2026-12-10", category="Side work")

    add_expense(
        ctx, actor, title="Home ration", amount=12000, category="Home ration",
        date="2026-12-02", paid_amount=12000, paid_date="2026-12-03",
    )
    add_expense(ctx, actor, title="Electricity bill", amount=4500, category="Utilities", date="2026-12-06")
    add_expense(
        ctx, actor, title="Groceries", amount=3000, category="Groceries",
        date="2026-12-04", paid_amount=1500, paid_date="2026-12-04",
    )
    add_expense(ctx, actor, title="Vegetables", amount=1200, expense_type="extra", date="2026-12-11")
    add_expense(ctx, actor, title="Meat", amount=2000, expense_type="extra", category="Meat", date="2026-12-12")

    borrowed_id = add_loan(ctx, actor, person="Sufyan", amount=10000, loan_type="borrowed", date="2026-12-05")
    ctx.loans.add_transaction(actor, borrowed_id, 5000, "2026-12-20", "First installment")
    lent_id = add_loan(ctx, actor, person="Bilal", amount=7000, loan_type="lent", date="2026-12-08")
    ctx.loans.add_transaction(actor, lent_id, 3000, "2026-12-25", "Part payment")
    return {"borrowed_id": borrowed_id, "lent_id": lent_id}


def test_dashboard_totals_match_documented_formulas(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    seed_december(ctx, actor)

    overview = ctx.dashboard.get_overview(actor, DEC)

    # Income
    assert overview["income_regular"] == 40000.0
    assert overview["income_extra"] == 5000.0
    assert overview["income_total"] == 45000.0

    # Expenses: only actually paid fixed amounts count
    assert overview["fixed_billed"] == 19500.0
    assert overview["fixed_paid"] == 13500.0  # 12,000 + 1,500
    assert overview["fixed_unpaid"] == 6000.0
    assert overview["extra_total"] == 3200.0
    assert overview["expense_total"] == 16700.0

    # Loans: principal is neither income nor an expense
    assert overview["loan_repaid_made"] == 5000.0
    assert overview["loan_received"] == 3000.0
    assert overview["income_total"] == 45000.0  # unchanged by borrowed/lent principal
    assert overview["expense_total"] == 16700.0

    # Net cash flow = income + repayment inflow - fixed paid - extra - repayment outflow
    assert overview["net_cash_flow"] == pytest.approx(45000 + 3000 - 13500 - 3200 - 5000)
    assert overview["net_cash_flow"] == 26300.0
    # Household surplus = income - fixed paid - extra
    assert overview["household_surplus"] == 28300.0

    # Outstanding balances as of period end
    assert overview["outstanding_borrowed"] == 5000.0  # 10,000 - 5,000
    assert overview["outstanding_lent"] == 4000.0  # 7,000 - 3,000

    # Available balance = opening balance + cumulative net cash flow
    assert overview["opening_balance"] == 0.0
    assert overview["available_balance"] == 26300.0


def test_outstanding_balances_respect_dates(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    seed_december(ctx, actor)
    before_loans = Period.for_month("2026-11")
    overview = ctx.dashboard.get_overview(actor, before_loans)
    assert overview["outstanding_borrowed"] == 0.0
    assert overview["outstanding_lent"] == 0.0
    assert overview["income_total"] == 0.0

    # Early December: the side income and extra expenses are not in range yet
    mid = Period.for_range("2026-12-01", "2026-12-07")
    mid_overview = ctx.dashboard.get_overview(actor, mid)
    assert mid_overview["income_total"] == 40000.0
    assert mid_overview["fixed_paid"] == 13500.0  # Dec 3 full + Dec 4 partial
    assert mid_overview["extra_total"] == 0.0
    assert mid_overview["outstanding_borrowed"] == 10000.0  # loan dated Dec 5
    assert mid_overview["outstanding_lent"] == 0.0  # lent only on Dec 8
    assert mid_overview["net_cash_flow"] == 40000 - 13500

    # Dec 9: both loans exist, still nothing repaid
    early = Period.for_range("2026-12-01", "2026-12-09")
    early_overview = ctx.dashboard.get_overview(actor, early)
    assert early_overview["outstanding_borrowed"] == 10000.0
    assert early_overview["outstanding_lent"] == 7000.0
    assert early_overview["loan_repaid_made"] == 0.0 and early_overview["loan_received"] == 0.0


def test_available_balance_uses_opening_balance_and_previous_months(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    ctx.settings.update_financial(actor, "50000", "2026-11-30", True)
    seed_december(ctx, actor)

    december = ctx.dashboard.get_overview(actor, DEC)
    assert december["opening_balance"] == 50000.0
    assert december["opening_balance_date"] == "2026-11-30"
    assert december["available_balance"] == 50000.0 + 26300.0

    add_income(ctx, actor, title="January salary", amount=50000, income_type="regular", date="2027-01-01")
    january = ctx.dashboard.get_overview(actor, Period.for_month("2027-01"))
    assert january["net_cash_flow"] == 50000.0
    assert january["available_balance"] == pytest.approx(50000 + 26300 + 50000)

    # Previous month is unchanged after new records are added to January
    december_again = ctx.dashboard.get_overview(actor, DEC)
    assert december_again["income_total"] == 45000.0
    assert december_again["net_cash_flow"] == 26300.0
    assert december_again["available_balance"] == 76300.0


def test_breakdown_trend_recent_and_history(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    seed_december(ctx, actor)
    add_income(ctx, actor, title="January salary", amount=50000, date="2027-01-02")
    add_expense(ctx, actor, title="January vegetables", amount=800, expense_type="extra", date="2027-01-05")

    breakdown = ctx.dashboard.category_breakdown(actor, DEC)
    assert [(b["name"], b["expense_type"], b["amount"]) for b in breakdown] == [
        ("Home ration", "fixed", 12000.0),
        ("Meat", "extra", 2000.0),
        ("Groceries", "fixed", 1500.0),
        ("Vegetables", "extra", 1200.0),
    ]

    trend = ctx.dashboard.trend(actor, Period.for_month("2027-01"), months=6)
    assert [item["month"] for item in trend] == ["2026-08", "2026-09", "2026-10", "2026-11", "2026-12", "2027-01"]
    by_month = {item["month"]: item for item in trend}
    assert by_month["2026-12"]["income_total"] == 45000.0
    assert by_month["2026-12"]["net_cash_flow"] == 26300.0
    assert by_month["2027-01"]["income_total"] == 50000.0
    assert by_month["2027-01"]["extra_total"] == 800.0
    assert by_month["2026-11"]["income_total"] == 0.0

    recent = ctx.dashboard.recent_transactions(actor, DEC, limit=4)
    assert len(recent) == 4
    assert [item["kind"] for item in recent[:2]] == ["Loan", "Loan"]  # Dec 25 and Dec 20
    assert recent[0]["description"] == "Bilal - Repayment received"

    history = ctx.dashboard.history(actor)
    assert [item["month"] for item in history] == ["2027-01", "2026-12"]
    assert history[1]["income_total"] == 45000.0 and history[1]["expense_count"] == 5
    assert history[1]["tx_count"] == 2 + 5 + 2
    assert history[0]["net_cash_flow"] == 50000.0 - 800.0


def test_automatic_recurring_bills_only_for_current_or_future_months(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    ctx.expenses.create_template(
        actor,
        {
            "title": "Home ration", "expected_amount": 12000, "due_day": 5, "notes": "",
            "category_id": expense_category_id(ctx, actor, "Home ration", "fixed"),
        },
    )
    this_month = current_month()
    assert ctx.ensure_recurring_bills(add_months(this_month, -1)) == 0
    assert ctx.ensure_recurring_bills(this_month) == 1
    assert ctx.ensure_recurring_bills(this_month) == 0
    assert ctx.ensure_recurring_bills(add_months(this_month, 1)) == 1

    ctx.settings.update_financial(actor, "0", "", False)
    assert ctx.ensure_recurring_bills(add_months(this_month, 2)) == 0

    ctx.auth.logout()
    ctx.auth.login("admin", ADMIN_PASSWORD)


# --------------------------------------------------------------- reports
REPORT_KEYS = [
    "income", "fixed_expenses", "extra_expenses", "borrowed",
    "lent", "repayments", "cash_flow", "categories",
]


def test_all_report_documents_build_with_expected_totals(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    seed_december(ctx, actor)

    docs = {key: ctx.reports.build_report(actor, key, DEC) for key in REPORT_KEYS}
    assert all(doc.title and doc.household == "My Household" for doc in docs.values())
    assert all(doc.generated_by == "admin" and doc.subtitle == "December 2026" for doc in docs.values())
    assert all(doc.sections for doc in docs.values())

    income_rows = docs["income"].sections[0].rows
    assert len(income_rows) == 2 and docs["income"].sections[0].totals[5] == 45000.0
    assert dict(docs["income"].summary)["Total income"] == "Rs. 45,000"

    fixed = docs["fixed_expenses"]
    assert dict(fixed.summary)["Actually paid"] == "Rs. 13,500"
    assert dict(fixed.summary)["Still unpaid"] == "Rs. 6,000"
    assert len(fixed.sections[0].rows) == 3
    assert len(fixed.sections[1].rows) == 2  # two payment records (12,000 and 1,500)

    assert dict(docs["extra_expenses"].summary)["Total extra expenses"] == "Rs. 3,200"

    borrowed = docs["borrowed"]
    assert dict(borrowed.summary)["Outstanding borrowed (period end)"] == "Rs. 5,000"
    assert dict(borrowed.summary)["Repaid this period"] == "Rs. 5,000"
    assert dict(borrowed.summary)["New borrowed this period"] == "Rs. 10,000"
    lent = docs["lent"]
    assert dict(lent.summary)["Outstanding lent (period end)"] == "Rs. 4,000"
    assert dict(lent.summary)["Received back this period"] == "Rs. 3,000"

    repayments = docs["repayments"]
    assert len(repayments.sections[0].rows) == 1 and len(repayments.sections[1].rows) == 1

    cash = docs["cash_flow"]
    cash_summary = dict(cash.summary)
    assert cash_summary["Net household cash flow"] == "Rs. 26,300"
    assert cash_summary["Household surplus"] == "Rs. 28,300"
    statement = {row[0]: row[1] for row in cash.sections[0].rows}
    assert statement["Fixed expenses paid"] == -13500.0
    assert statement["Repayments made (borrowed money)"] == -5000.0
    assert cash.sections[0].totals == ["Net household cash flow", 26300.0]

    categories = docs["categories"]
    assert categories.sections[0].totals == ["Total", "", 16700.0, "100%"]
    assert categories.sections[0].rows[0][0] == "Home ration"

    # Multi-month (custom range) cash-flow report includes the monthly overview
    span = Period.for_range("2026-12-01", "2027-01-31")
    add_income(ctx, actor, title="January salary", amount=50000, date="2027-01-02")
    span_doc = ctx.reports.build_report(actor, "cash_flow", span)
    assert len(span_doc.sections) == 2
    assert [row[0] for row in span_doc.sections[1].rows] == ["December 2026", "January 2027"]
    assert span_doc.sections[1].totals[-1] == pytest.approx(26300.0 + 50000.0)


def test_pdf_excel_exports_and_permissions(admin_ctx, tmp_path):
    ctx = admin_ctx
    admin = ctx.auth.current_user
    seed_december(ctx, admin)

    doc = ctx.reports.build_report(admin, "cash_flow", DEC)
    pdf_path = ctx.reports.export_pdf(admin, doc)
    xlsx_path = ctx.reports.export_excel(admin, doc)
    assert pdf_path.exists() and pdf_path.parent == ctx.paths.pdf_dir
    assert pdf_path.suffix == ".pdf" and pdf_path.stat().st_size > 2000
    assert pdf_path.read_bytes()[:5] == b"%PDF-"
    assert xlsx_path.exists() and xlsx_path.suffix == ".xlsx" and xlsx_path.parent == ctx.paths.excel_dir

    workbook = load_workbook(xlsx_path)
    sheet = workbook.active
    values = [sheet.cell(row=row, column=1).value for row in range(1, sheet.max_row + 1)]
    numbers = [
        cell.value
        for row in sheet.iter_rows()
        for cell in row
        if isinstance(cell.value, (int, float)) and not isinstance(cell.value, bool)
    ]
    assert "Monthly cash-flow report" in values
    assert "Cash-flow statement" in values
    assert any(abs(number - 26300.0) < 0.001 for number in numbers)
    assert -13500.0 in numbers

    for key in ("income", "fixed_expenses", "borrowed"):
        other = ctx.reports.build_report(admin, key, DEC)
        assert ctx.reports.export_pdf(admin, other).stat().st_size > 2000
        assert ctx.reports.export_excel(admin, other).exists()

    actions = [log.action for log in ctx.repos["audit"].list(limit=80)]
    assert actions.count("report.exported") >= 8

    # Accountant can export; Viewer can view but not export
    make_user(ctx, admin, "acct", "Accountant", ACCOUNTANT_PASSWORD)
    make_user(ctx, admin, "viewer", "Viewer", VIEWER_PASSWORD)
    acct = switch_login(ctx, "acct", ACCOUNTANT_PASSWORD)
    acct_doc = ctx.reports.build_report(acct, "income", DEC)
    assert ctx.reports.export_pdf(acct, acct_doc).exists()

    viewer = switch_login(ctx, "viewer", VIEWER_PASSWORD)
    viewer_doc = ctx.reports.build_report(viewer, "income", DEC)
    with pytest.raises(PermissionDeniedError):
        ctx.reports.export_pdf(viewer, viewer_doc)
    with pytest.raises(PermissionDeniedError):
        ctx.reports.export_excel(viewer, viewer_doc)


def test_report_preview_html_contains_sections(admin_ctx):
    ctx = admin_ctx
    actor = ctx.auth.current_user
    seed_december(ctx, actor)
    doc = ctx.reports.build_report(actor, "categories", DEC)
    html = ctx.reports.preview_html(doc)
    assert "<h1>Category-wise expense report</h1>" in html
    assert "Home ration" in html
    assert "16,700" in html
