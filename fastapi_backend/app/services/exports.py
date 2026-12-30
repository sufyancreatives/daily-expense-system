"""PDF (ReportLab), Excel (OpenPyXL) and CSV exports for tenant and platform reports.

Exports receive already-built report dictionaries that were computed from the
authenticated user's own data (or platform-only user statistics for admins).
"""

from __future__ import annotations

import csv
import io
from datetime import datetime
from decimal import Decimal, InvalidOperation
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

BRAND = "#3867e8"
NAVY = "#111c35"
MUTED = "#6b7794"
LIGHT = "#f5f7fb"


def _money(value) -> str:
    try:
        return f"Rs. {Decimal(str(value)):,.2f}"
    except (InvalidOperation, ValueError, TypeError):
        return str(value or "")


def _num(value) -> float:
    try:
        return float(Decimal(str(value)))
    except (InvalidOperation, ValueError, TypeError):
        return 0.0


def _esc(value) -> str:
    return escape(str(value if value is not None else ""))


# ===========================================================================
# PDF helpers
# ===========================================================================
_styles = getSampleStyleSheet()
_title_style = ParagraphStyle("HFTitle", parent=_styles["Title"], fontName="Helvetica-Bold", fontSize=18, textColor=colors.HexColor(NAVY), alignment=0, spaceAfter=2)
_sub_style = ParagraphStyle("HFSub", parent=_styles["Normal"], fontName="Helvetica", fontSize=9, textColor=colors.HexColor(MUTED), spaceAfter=10)
_h2_style = ParagraphStyle("HFH2", parent=_styles["Heading2"], fontName="Helvetica-Bold", fontSize=11.5, textColor=colors.HexColor(NAVY), spaceBefore=10, spaceAfter=5)
_cell_style = ParagraphStyle("HFCell", parent=_styles["Normal"], fontName="Helvetica", fontSize=8, leading=10, textColor=colors.HexColor(NAVY))
_cell_right = ParagraphStyle("HFCellR", parent=_cell_style, alignment=2)
_head_style = ParagraphStyle("HFHead", parent=_styles["Normal"], fontName="Helvetica-Bold", fontSize=8, leading=10, textColor=colors.white)


def _pdf_doc(title: str, subtitle: str):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
        title=title, author="HomeFlow",
    )
    story = [Paragraph(_esc(title), _title_style), Paragraph(_esc(subtitle), _sub_style)]
    return buf, doc, story


def _pdf_table(story, headers: list[str], rows: list[list], widths: list[float] | None = None, right_cols: set[int] | None = None):
    right_cols = right_cols or set()
    data = []
    head = [Paragraph(_esc(h), _head_style) for h in headers]
    data.append(head)
    if not rows:
        rows = [["No records for this period."] + [""] * (len(headers) - 1)]
    for row in rows:
        cells = []
        for idx, val in enumerate(row):
            style = _cell_right if idx in right_cols else _cell_style
            cells.append(Paragraph(_esc(val), style))
        data.append(cells)
    table = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(BRAND)),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor(LIGHT)]),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#dfe5f2")),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    story.append(table)
    story.append(Spacer(1, 4 * mm))


def _kv_table(story, pairs: list[tuple[str, str]], widths=(95 * mm, 85 * mm)):
    data = [[Paragraph(_esc(k), _cell_style), Paragraph(_esc(v), _cell_style)] for k, v in pairs]
    t = Table(data, colWidths=list(widths), hAlign="LEFT")
    t.setStyle(
        TableStyle(
            [
                ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, colors.HexColor(LIGHT)]),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#dfe5f2")),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(t)
    story.append(Spacer(1, 3 * mm))


def _pdf_finish(doc, story, buf: io.BytesIO) -> bytes:
    doc.build(story)
    return buf.getvalue()


def _summary_pairs(summary: dict) -> list[tuple[str, str]]:
    pairs = [
        ("Total income (regular + extra + lent)", _money(summary["total_income"])),
        ("Regular income", _money(summary["regular_income"])),
        ("Extra income", _money(summary["extra_income"])),
        ("Lent money", _money(summary["lent_money"])),
        ("Fixed expenses (monthly bills)", _money(summary["fixed_expenses_billed"])),
        ("Fixed expenses paid (cash paid this month)", _money(summary["fixed_expenses_paid"])),
        ("Unpaid fixed bills", _money(summary["unpaid_fixed_bills"])),
        ("Daily / extra expenses", _money(summary["daily_expenses"])),
        ("Borrowed money", _money(summary["borrowed_money"])),
        ("Total expenses (daily + fixed + borrowed)", _money(summary["total_expenses"])),
        ("Remaining balance (total income - total expenses)", _money(summary["remaining_balance"])),
        ("Borrowed repayments made (separate)", _money(summary["borrowing_repayments_made"])),
        ("Lent money received back (separate)", _money(summary["lending_receipts_received"])),
        ("Outstanding borrowed balance (all loans)", _money(summary.get("borrowed_total_outstanding", "0"))),
        ("Outstanding lent balance (all loans)", _money(summary.get("lent_total_outstanding", "0"))),
    ]
    if summary.get("opening_balance_configured"):
        pairs.extend(
            [
                ("Opening balance (configured)", _money(summary["opening_balance"])),
                ("Opening balance for this month", _money(summary["month_opening_balance"])),
                ("Available balance (opening + cumulative remaining balance)", _money(summary["available_balance"])),
            ]
        )
    else:
        pairs.extend(
            [
                ("Opening balance", "Not configured (showing cumulative remaining balance instead)"),
                ("Cumulative remaining balance to date", _money(summary.get("cumulative_net_cash_flow", "0"))),
            ]
        )
    return pairs


def _income_rows(report: dict) -> list[list]:
    return [
        [
            i["received_date"],
            i["title"],
            i.get("category_name") or "",
            "Regular" if i["income_type"] == "regular" else "Extra",
            _money(i["amount"]),
            i.get("description") or "",
        ]
        for i in report["income"]["items"]
    ]


def _fixed_rows(report: dict) -> list[list]:
    return [
        [
            b.get("due_date") or "",
            b["title"],
            b.get("category_name") or "",
            _money(b["amount"]),
            _money(b["paid_amount"]),
            _money(b["remaining_amount"]),
            b["status"].replace("_", " "),
        ]
        for b in report["fixed_expenses"]["items"]
    ]


def _daily_rows(report: dict) -> list[list]:
    return [
        [e["expense_date"], e["title"], e.get("category_name") or "", _money(e["amount"]), e.get("notes") or ""]
        for e in report["daily_expenses"]["items"]
    ]


def _loan_rows(items: list[dict], settled_label: str) -> list[list]:
    return [
        [
            l["person_name"],
            l.get("contact_number") or "",
            l["loan_date"],
            _money(l["original_amount"]),
            _money(l["settled_amount"]),
            _money(l["outstanding_amount"]),
            l["status"],
        ]
        for l in items
    ]


def _tx_rows(items: list[dict]) -> list[list]:
    return [
        [t["transaction_date"], t["person_name"], _money(t["amount"]), t.get("notes") or ""]
        for t in items
    ]


def _category_rows(items: list[dict]) -> list[list]:
    return [
        [c["name"], c.get("type", "income"), _money(c["amount"])] for c in items
    ]


def _monthly_pdf(report: dict) -> bytes:
    period = report["period"]
    s = report["summary"]
    title = f"Monthly Financial Report — {period['label']}"
    subtitle = f"User: {period['user']['full_name']} ({period['user']['email']})  |  Generated: {period['generated_at']}"
    buf, doc, story = _pdf_doc(title, subtitle)

    story.append(Paragraph("Summary", _h2_style))
    _kv_table(story, _summary_pairs(s))

    cf = report["cash_flow"]
    story.append(Paragraph("Income, Expenses & Remaining Balance", _h2_style))
    _kv_table(
        story,
        [
            ("Income: regular + extra + lent money", _money(cf["income"])),
            ("Expenses: daily + fixed expenses + borrowed money", "-" + _money(cf["total_expenses"])),
            ("Remaining balance", _money(cf["remaining_balance"])),
            ("Borrowed repayments made (not a new expense)", _money(cf["borrowing_repayments_made"])),
            ("Lent money received back (not new income)", _money(cf["lending_receipts_received"])),
            ("Fixed expense cash payments (tracking only)", _money(cf["fixed_expenses_paid"])),
            ("Available balance" if cf.get("opening_balance_configured") else "Available balance (not configured)", _money(cf["available_balance"]) if cf.get("available_balance") is not None else "N/A — opening balance not configured"),
        ],
    )

    w6 = [22 * mm, 42 * mm, 28 * mm, 18 * mm, 24 * mm, 46 * mm]
    story.append(Paragraph("Income", _h2_style))
    _pdf_table(
        story,
        ["Date", "Title", "Category", "Type", "Amount", "Description"],
        _income_rows(report),
        w6,
        {4},
    )
    story.append(
        Paragraph(
            f"Totals — Regular: {_money(s['regular_income'])} | Extra: {_money(s['extra_income'])} | "
            f"Lent money: {_money(s['lent_money'])} | Total income: {_money(s['total_income'])}",
            _cell_style,
        )
    )
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("Fixed Expenses (Monthly Bills)", _h2_style))
    _pdf_table(
        story,
        ["Due", "Title", "Category", "Bill", "Paid", "Remaining", "Status"],
        _fixed_rows(report),
        [19 * mm, 38 * mm, 24 * mm, 24 * mm, 24 * mm, 24 * mm, 27 * mm],
        {3, 4, 5},
    )
    ft = report["fixed_expenses"]["totals"]
    story.append(
        Paragraph(
            f"Billed: {_money(ft['billed'])} | Paid against these bills: {_money(ft['paid_against_bills'])} | "
            f"Unpaid: {_money(ft['unpaid'])} | Cash paid this month: {_money(ft['paid_this_month'])}",
            _cell_style,
        )
    )
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("Daily / Extra Expenses", _h2_style))
    _pdf_table(
        story,
        ["Date", "Description", "Category", "Amount", "Notes"],
        _daily_rows(report),
        [22 * mm, 46 * mm, 34 * mm, 28 * mm, 50 * mm],
        {3},
    )
    story.append(Paragraph(f"Daily expenses total: {_money(report['daily_expenses']['totals']['total'])}", _cell_style))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("Borrowed Money (Udhar) — Liability", _h2_style))
    _pdf_table(
        story,
        ["Person", "Contact", "Date", "Principal", "Repaid", "Outstanding", "Status"],
        _loan_rows(report["borrowing"]["items"], "Repaid"),
        [30 * mm, 24 * mm, 21 * mm, 25 * mm, 25 * mm, 27 * mm, 28 * mm],
        {3, 4, 5},
    )
    bt = report["borrowing"]["totals"]
    story.append(
        Paragraph(
            f"Principal: {_money(bt['original'])} | Repaid: {_money(bt['repaid'])} | "
            f"Outstanding: {_money(bt['outstanding'])} | Repaid this month: {_money(bt['repaid_this_month'])}",
            _cell_style,
        )
    )
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("Lent Money — Receivable", _h2_style))
    _pdf_table(
        story,
        ["Person", "Contact", "Date", "Principal", "Received", "Outstanding", "Status"],
        _loan_rows(report["lending"]["items"], "Received"),
        [30 * mm, 24 * mm, 21 * mm, 25 * mm, 25 * mm, 27 * mm, 28 * mm],
        {3, 4, 5},
    )
    lt = report["lending"]["totals"]
    story.append(
        Paragraph(
            f"Principal: {_money(lt['original'])} | Received: {_money(lt['received'])} | "
            f"Outstanding: {_money(lt['outstanding'])} | Received this month: {_money(lt['received_this_month'])}",
            _cell_style,
        )
    )
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("Repayments Made This Month", _h2_style))
    _pdf_table(story, ["Date", "Person", "Amount", "Notes"], _tx_rows(report["repayments"]["items"]), [24 * mm, 46 * mm, 30 * mm, 80 * mm], {2})
    story.append(Paragraph(f"Repayments total: {_money(report['repayments']['total'])}", _cell_style))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("Lent Money Received This Month", _h2_style))
    _pdf_table(story, ["Date", "Person", "Amount", "Notes"], _tx_rows(report["receipts"]["items"]), [24 * mm, 46 * mm, 30 * mm, 80 * mm], {2})
    story.append(Paragraph(f"Receipts total: {_money(report['receipts']['total'])}", _cell_style))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("Category-wise Breakdown", _h2_style))
    cats = _category_rows(report["category_breakdown"]["expenses"]) + _category_rows(report["category_breakdown"]["income"])
    _pdf_table(story, ["Category", "Type", "Amount"], cats, [90 * mm, 45 * mm, 45 * mm], {2})
    return _pdf_finish(doc, story, buf)


def _annual_pdf(report: dict) -> bytes:
    period = report["period"]
    s = report["summary"]
    buf, doc, story = _pdf_doc(
        f"Annual Financial Report — {period['label']}",
        f"User: {period['user']['full_name']} ({period['user']['email']})  |  Generated: {period['generated_at']}",
    )
    story.append(Paragraph("Annual Summary", _h2_style))
    _kv_table(
        story,
        [
            ("Total income (regular + extra + lent)", _money(s["total_income"])),
            ("Regular income", _money(s["regular_income"])),
            ("Extra income", _money(s["extra_income"])),
            ("Lent money", _money(s["lent_money"])),
            ("Fixed expenses (monthly bills)", _money(s["fixed_expenses_billed"])),
            ("Fixed expenses paid", _money(s["fixed_expenses_paid"])),
            ("Daily / extra expenses", _money(s["daily_expenses"])),
            ("Borrowed money", _money(s["borrowed_money"])),
            ("Total expenses (daily + fixed + borrowed)", _money(s["total_expenses"])),
            ("Remaining balance (total income - total expenses)", _money(s["remaining_balance"])),
            ("Borrowed repayments made (separate)", _money(s["borrowing_repayments_made"])),
            ("Lent money received back (separate)", _money(s["lending_receipts_received"])),
            (
                "Available balance" if s.get("opening_balance_configured") else "Available balance (not configured)",
                _money(s["available_balance"]) if s.get("available_balance") is not None else f"Not configured — cumulative remaining balance {_money(s.get('cumulative_net_cash_flow', '0'))}",
            ),
            ("Outstanding borrowed balance", _money(s.get("borrowed_total_outstanding", "0"))),
            ("Outstanding lent balance", _money(s.get("lent_total_outstanding", "0"))),
        ],
    )
    story.append(Paragraph("Monthly Breakdown", _h2_style))
    rows = [
        [
            m["label"],
            _money(m["regular_income"]),
            _money(m["extra_income"]),
            _money(m["lent_money"]),
            _money(m["total_income"]),
            _money(m["fixed_expenses_billed"]),
            _money(m["daily_expenses"]),
            _money(m["borrowed_money"]),
            _money(m["total_expenses"]),
            _money(m["remaining_balance"]),
        ]
        for m in report["months"]
    ]
    _pdf_table(
        story,
        ["Month", "Regular", "Extra", "Lent", "Income", "Fixed", "Daily", "Borrowed", "Expenses", "Remaining"],
        rows,
        [18 * mm, 19 * mm, 17 * mm, 17 * mm, 20 * mm, 19 * mm, 17 * mm, 20 * mm, 20 * mm, 23 * mm],
        {1, 2, 3, 4, 5, 6, 7, 8, 9},
    )
    story.append(Paragraph("Category-wise Breakdown (Year)", _h2_style))
    cats = _category_rows(report["category_breakdown"]["expenses"]) + _category_rows(report["category_breakdown"]["income"])
    _pdf_table(story, ["Category", "Type", "Amount"], cats, [90 * mm, 45 * mm, 45 * mm], {2})
    return _pdf_finish(doc, story, buf)


# ===========================================================================
# Excel helpers
# ===========================================================================
_THIN = Side(style="thin", color="DFE5F2")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _xl_header(ws, headers: list[str], row: int = 1) -> None:
    fill = PatternFill("solid", fgColor="3867E8")
    for col, header in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=col, value=header)
        cell.font = Font(bold=True, color="FFFFFF", size=10)
        cell.fill = fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    ws.freeze_panes = ws.cell(row=row + 1, column=1)


def _xl_widths(ws, widths: list[int]) -> None:
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width


def _xl_money(ws, row: int, col: int) -> None:
    cell = ws.cell(row=row, column=col)
    cell.number_format = "#,##0.00"
    cell.alignment = Alignment(horizontal="right")


def _xl_sheet(wb: Workbook, title: str, headers: list[str], rows: list[list], money_cols: set[int] | None = None, widths: list[int] | None = None):
    ws = wb.create_sheet(title)
    _xl_header(ws, headers)
    money_cols = money_cols or set()
    for r_idx, row in enumerate(rows, start=2):
        for c_idx, value in enumerate(row, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=value)
            cell.border = _BORDER
            cell.font = Font(size=10, color="111C35")
            if c_idx in money_cols:
                _xl_money(ws, r_idx, c_idx)
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(1, len(rows) + 1)}"
    if widths:
        _xl_widths(ws, widths)
        ws.auto_filter.ref = None
    return ws


def _xl_kv(wb: Workbook, title: str, pairs: list[tuple[str, str]]):
    ws = wb.create_sheet(title)
    _xl_header(ws, ["Item", "Value"])
    for r_idx, (key, value) in enumerate(pairs, start=2):
        a = ws.cell(row=r_idx, column=1, value=key)
        b = ws.cell(row=r_idx, column=2, value=value)
        a.border = _BORDER
        b.border = _BORDER
    ws.column_dimensions["A"].width = 48
    ws.column_dimensions["B"].width = 34
    return ws


def _monthly_xlsx(report: dict) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    s = report["summary"]
    p = report["period"]
    _xl_kv(
        wb,
        "Summary",
        [("Report", f"Monthly financial report — {p['label']}"), ("User", f"{p['user']['full_name']} ({p['user']['email']})"), ("Generated at", p["generated_at"])]
        + _summary_pairs(s),
    )
    _xl_sheet(
        wb, "Income", ["Date", "Title", "Category", "Type", "Amount", "Description"],
        [
            [i["received_date"], i["title"], i.get("category_name") or "", i["income_type"], _num(i["amount"]), i.get("description") or ""]
            for i in report["income"]["items"]
        ],
        {5}, [13, 34, 20, 10, 14, 40],
    )
    _xl_sheet(
        wb, "Fixed Expenses", ["Due date", "Title", "Category", "Bill", "Paid", "Remaining", "Status", "Notes"],
        [
            [b.get("due_date") or "", b["title"], b.get("category_name") or "", _num(b["amount"]), _num(b["paid_amount"]), _num(b["remaining_amount"]), b["status"], b.get("notes") or ""]
            for b in report["fixed_expenses"]["items"]
        ],
        {4, 5, 6}, [13, 32, 20, 13, 13, 13, 15, 34],
    )
    _xl_sheet(
        wb, "Daily Expenses", ["Date", "Description", "Category", "Amount", "Notes"],
        [[e["expense_date"], e["title"], e.get("category_name") or "", _num(e["amount"]), e.get("notes") or ""] for e in report["daily_expenses"]["items"]],
        {4}, [13, 36, 20, 14, 36],
    )
    _xl_sheet(
        wb, "Borrowing", ["Person", "Contact", "Loan date", "Original", "Repaid", "Outstanding", "Status", "Description"],
        [[l["person_name"], l.get("contact_number") or "", l["loan_date"], _num(l["original_amount"]), _num(l["settled_amount"]), _num(l["outstanding_amount"]), l["status"], l.get("description") or ""] for l in report["borrowing"]["items"]],
        {4, 5, 6}, [24, 16, 13, 14, 14, 14, 12, 36],
    )
    _xl_sheet(
        wb, "Lending", ["Person", "Contact", "Loan date", "Original", "Received", "Outstanding", "Status", "Description"],
        [[l["person_name"], l.get("contact_number") or "", l["loan_date"], _num(l["original_amount"]), _num(l["settled_amount"]), _num(l["outstanding_amount"]), l["status"], l.get("description") or ""] for l in report["lending"]["items"]],
        {4, 5, 6}, [24, 16, 13, 14, 14, 14, 12, 36],
    )
    _xl_sheet(
        wb, "Repayments", ["Date", "Person", "Amount", "Notes"],
        [[t["transaction_date"], t["person_name"], _num(t["amount"]), t.get("notes") or ""] for t in report["repayments"]["items"]],
        {3}, [13, 26, 14, 36],
    )
    _xl_sheet(
        wb, "Receipts", ["Date", "Person", "Amount", "Notes"],
        [[t["transaction_date"], t["person_name"], _num(t["amount"]), t.get("notes") or ""] for t in report["receipts"]["items"]],
        {3}, [13, 26, 14, 36],
    )
    _xl_sheet(
        wb, "Categories", ["Category", "Type", "Amount"],
        [[c["name"], c.get("type", "income"), _num(c["amount"])] for c in report["category_breakdown"]["expenses"] + report["category_breakdown"]["income"]],
        {3}, [30, 16, 16],
    )
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _annual_xlsx(report: dict) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    p = report["period"]
    s = report["summary"]
    pairs = [
        ("Report", f"Annual financial report — {p['label']}"),
        ("User", f"{p['user']['full_name']} ({p['user']['email']})"),
        ("Generated at", p["generated_at"]),
        ("Total income (regular + extra + lent)", _money(s["total_income"])),
        ("Regular income", _money(s["regular_income"])),
        ("Extra income", _money(s["extra_income"])),
        ("Lent money", _money(s["lent_money"])),
        ("Fixed expenses (monthly bills)", _money(s["fixed_expenses_billed"])),
        ("Fixed expenses paid", _money(s["fixed_expenses_paid"])),
        ("Daily / extra expenses", _money(s["daily_expenses"])),
        ("Borrowed money", _money(s["borrowed_money"])),
        ("Total expenses (daily + fixed + borrowed)", _money(s["total_expenses"])),
        ("Remaining balance (total income - total expenses)", _money(s["remaining_balance"])),
        ("Borrowed repayments made (separate)", _money(s["borrowing_repayments_made"])),
        ("Lent money received back (separate)", _money(s["lending_receipts_received"])),
        (
            "Available balance" if s.get("opening_balance_configured") else "Available balance (not configured)",
            _money(s["available_balance"]) if s.get("available_balance") is not None else f"Not configured — cumulative remaining balance {_money(s.get('cumulative_net_cash_flow', '0'))}",
        ),
        ("Outstanding borrowed balance", _money(s.get("borrowed_total_outstanding", "0"))),
        ("Outstanding lent balance", _money(s.get("lent_total_outstanding", "0"))),
    ]
    _xl_kv(wb, "Summary", pairs)
    _xl_sheet(
        wb, "Monthly",
        ["Month", "Regular income", "Extra income", "Lent money", "Total income", "Fixed expenses", "Daily expenses", "Borrowed money", "Total expenses", "Remaining balance", "Borrowed repayments", "Lending receipts"],
        [
            [m["label"], _num(m["regular_income"]), _num(m["extra_income"]), _num(m["lent_money"]), _num(m["total_income"]), _num(m["fixed_expenses_billed"]), _num(m["daily_expenses"]), _num(m["borrowed_money"]), _num(m["total_expenses"]), _num(m["remaining_balance"]), _num(m["borrowing_repayments_made"]), _num(m["lending_receipts_received"])]
            for m in report["months"]
        ],
        {2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12}, [14, 15, 13, 12, 14, 14, 14, 14, 14, 16, 18, 17],
    )
    _xl_sheet(
        wb, "Categories", ["Category", "Type", "Amount"],
        [[c["name"], c.get("type", "income"), _num(c["amount"])] for c in report["category_breakdown"]["expenses"] + report["category_breakdown"]["income"]],
        {3}, [30, 16, 16],
    )
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ===========================================================================
# CSV helpers
# ===========================================================================
def _csv_section(writer, title: str, headers: list[str], rows: list[list]) -> None:
    writer.writerow([title])
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    writer.writerow([])


def _monthly_csv(report: dict) -> bytes:
    out = io.StringIO()
    w = csv.writer(out)
    p = report["period"]
    s = report["summary"]
    w.writerow([f"Monthly Financial Report - {p['label']}"])
    w.writerow(["User", p["user"]["full_name"], p["user"]["email"]])
    w.writerow(["Generated at", p["generated_at"]])
    w.writerow([])
    _csv_section(w, "Summary", ["Item", "Value"], [[k, v] for k, v in _summary_pairs(s)])
    _csv_section(
        w, "Income", ["Date", "Title", "Category", "Type", "Amount", "Description"],
        [[i["received_date"], i["title"], i.get("category_name") or "", i["income_type"], i["amount"], i.get("description") or ""] for i in report["income"]["items"]],
    )
    _csv_section(
        w, "Fixed Expenses", ["Due date", "Title", "Category", "Bill", "Paid", "Remaining", "Status"],
        [[b.get("due_date") or "", b["title"], b.get("category_name") or "", b["amount"], b["paid_amount"], b["remaining_amount"], b["status"]] for b in report["fixed_expenses"]["items"]],
    )
    _csv_section(
        w, "Daily Expenses", ["Date", "Description", "Category", "Amount", "Notes"],
        [[e["expense_date"], e["title"], e.get("category_name") or "", e["amount"], e.get("notes") or ""] for e in report["daily_expenses"]["items"]],
    )
    _csv_section(
        w, "Borrowing", ["Person", "Contact", "Loan date", "Original", "Repaid", "Outstanding", "Status"],
        [[l["person_name"], l.get("contact_number") or "", l["loan_date"], l["original_amount"], l["settled_amount"], l["outstanding_amount"], l["status"]] for l in report["borrowing"]["items"]],
    )
    _csv_section(
        w, "Lending", ["Person", "Contact", "Loan date", "Original", "Received", "Outstanding", "Status"],
        [[l["person_name"], l.get("contact_number") or "", l["loan_date"], l["original_amount"], l["settled_amount"], l["outstanding_amount"], l["status"]] for l in report["lending"]["items"]],
    )
    _csv_section(w, "Repayments", ["Date", "Person", "Amount", "Notes"], [[t["transaction_date"], t["person_name"], t["amount"], t.get("notes") or ""] for t in report["repayments"]["items"]])
    _csv_section(w, "Receipts", ["Date", "Person", "Amount", "Notes"], [[t["transaction_date"], t["person_name"], t["amount"], t.get("notes") or ""] for t in report["receipts"]["items"]])
    _csv_section(
        w, "Categories", ["Category", "Type", "Amount"],
        [[c["name"], c.get("type", "income"), c["amount"]] for c in report["category_breakdown"]["expenses"] + report["category_breakdown"]["income"]],
    )
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def _annual_csv(report: dict) -> bytes:
    out = io.StringIO()
    w = csv.writer(out)
    p = report["period"]
    s = report["summary"]
    w.writerow([f"Annual Financial Report - {p['label']}"])
    w.writerow(["User", p["user"]["full_name"], p["user"]["email"]])
    w.writerow([])
    _csv_section(
        w, "Summary", ["Item", "Value"],
        [
            ["Total income (regular + extra + lent)", s["total_income"]], ["Regular income", s["regular_income"]], ["Extra income", s["extra_income"]], ["Lent money", s["lent_money"]],
            ["Fixed expenses (monthly bills)", s["fixed_expenses_billed"]], ["Fixed expenses paid", s["fixed_expenses_paid"]], ["Daily expenses", s["daily_expenses"]], ["Borrowed money", s["borrowed_money"]],
            ["Total expenses (daily + fixed + borrowed)", s["total_expenses"]], ["Remaining balance", s["remaining_balance"]],
            ["Borrowed repayments", s["borrowing_repayments_made"]], ["Lending receipts", s["lending_receipts_received"]],
        ],
    )
    _csv_section(
        w, "Monthly Breakdown",
        ["Month", "Regular", "Extra", "Lent money", "Total income", "Fixed expenses", "Daily", "Borrowed money", "Total expenses", "Remaining balance", "Borrowed repayments", "Lending receipts"],
        [[m["label"], m["regular_income"], m["extra_income"], m["lent_money"], m["total_income"], m["fixed_expenses_billed"], m["daily_expenses"], m["borrowed_money"], m["total_expenses"], m["remaining_balance"], m["borrowing_repayments_made"], m["lending_receipts_received"]] for m in report["months"]],
    )
    _csv_section(
        w, "Categories", ["Category", "Type", "Amount"],
        [[c["name"], c.get("type", "income"), c["amount"]] for c in report["category_breakdown"]["expenses"] + report["category_breakdown"]["income"]],
    )
    return ("\ufeff" + out.getvalue()).encode("utf-8")


# ===========================================================================
# Public entry points
# ===========================================================================
MEDIA_TYPES = {
    "pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
}


def export_monthly_report(report: dict, fmt: str) -> tuple[bytes, str, str]:
    month = report["period"]["month"]
    if fmt == "pdf":
        return _monthly_pdf(report), MEDIA_TYPES["pdf"], f"homeflow-report-{month}.pdf"
    if fmt == "xlsx":
        return _monthly_xlsx(report), MEDIA_TYPES["xlsx"], f"homeflow-report-{month}.xlsx"
    return _monthly_csv(report), MEDIA_TYPES["csv"], f"homeflow-report-{month}.csv"


def export_annual_report(report: dict, fmt: str) -> tuple[bytes, str, str]:
    year = report["period"]["year"]
    if fmt == "pdf":
        return _annual_pdf(report), MEDIA_TYPES["pdf"], f"homeflow-annual-report-{year}.pdf"
    if fmt == "xlsx":
        return _annual_xlsx(report), MEDIA_TYPES["xlsx"], f"homeflow-annual-report-{year}.xlsx"
    return _annual_csv(report), MEDIA_TYPES["csv"], f"homeflow-annual-report-{year}.csv"


# ---------------------------------------------------------------------------
# Platform (Super Admin) reports: user statistics only, no financial data
# ---------------------------------------------------------------------------
def _platform_pdf(report: dict) -> bytes:
    year = report["year"]
    s = report["summary"]
    buf, doc, story = _pdf_doc(
        f"Platform Report — {year}",
        f"User statistics only. Private household financial records are never included. Generated: {report['generated_at']}",
    )
    story.append(Paragraph("Platform Summary", _h2_style))
    _kv_table(
        story,
        [
            ("Total registered users", str(s["total_users"])),
            ("Active users", str(s["active_users"])),
            ("Inactive users", str(s["inactive_users"])),
            ("Suspended users", str(s["suspended_users"])),
            ("Pending verification", str(s["pending_users"])),
            ("Verified email accounts", str(s["verified_users"])),
            ("Unverified accounts", str(s["unverified_users"])),
            ("New registrations this year", str(s["new_this_year"])),
            ("New registrations this month", str(s["new_this_month"])),
            ("New registrations today", str(s["new_today"])),
            ("Suspensions recorded this year", str(s.get("suspensions_this_year", 0))),
        ],
    )
    story.append(Paragraph("Monthly Growth & Activity", _h2_style))
    rows = [
        [m["label"], str(m["new_users"]), str(m["verified_users"]), str(m["active_users"]), str(m["suspended_accounts"]), str(m["deleted_accounts"])]
        for m in report["months"]
    ]
    _pdf_table(story, ["Month", "New users", "Verified", "Active users", "Suspended", "Deleted"], rows, [34 * mm, 28 * mm, 26 * mm, 30 * mm, 30 * mm, 30 * mm], {1, 2, 3, 4, 5})
    story.append(Paragraph("Account Status Breakdown", _h2_style))
    _pdf_table(story, ["Status", "Users"], [[k.replace("_", " ").title(), str(v)] for k, v in report["status_breakdown"].items()], [90 * mm, 40 * mm], {1})
    return _pdf_finish(doc, story, buf)


def _platform_xlsx(report: dict) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    s = report["summary"]
    _xl_kv(
        wb, "Summary",
        [
            ("Platform report year", str(report["year"])),
            ("Generated at", report["generated_at"]),
            ("Total registered users", s["total_users"]),
            ("Active users", s["active_users"]),
            ("Inactive users", s["inactive_users"]),
            ("Suspended users", s["suspended_users"]),
            ("Pending verification", s["pending_users"]),
            ("Verified email accounts", s["verified_users"]),
            ("Unverified accounts", s["unverified_users"]),
            ("New registrations this year", s["new_this_year"]),
            ("New registrations this month", s["new_this_month"]),
            ("New registrations today", s["new_today"]),
            ("Suspensions this year", s.get("suspensions_this_year", 0)),
        ],
    )
    _xl_sheet(
        wb, "Monthly",
        ["Month", "New users", "Verified users", "Active users", "Suspended accounts", "Deleted accounts"],
        [[m["label"], m["new_users"], m["verified_users"], m["active_users"], m["suspended_accounts"], m["deleted_accounts"]] for m in report["months"]],
        set(), [16, 12, 15, 14, 20, 16],
    )
    _xl_sheet(wb, "Status", ["Status", "Users"], [[k, v] for k, v in report["status_breakdown"].items()], set(), [20, 12])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _platform_csv(report: dict) -> bytes:
    out = io.StringIO()
    w = csv.writer(out)
    s = report["summary"]
    w.writerow([f"Platform Report - {report['year']} (user statistics only)"])
    w.writerow(["Generated at", report["generated_at"]])
    w.writerow([])
    _csv_section(w, "Summary", ["Metric", "Value"], [[k, v] for k, v in s.items()])
    _csv_section(
        w, "Monthly", ["Month", "New users", "Verified users", "Active users", "Suspended accounts", "Deleted accounts"],
        [[m["label"], m["new_users"], m["verified_users"], m["active_users"], m["suspended_accounts"], m["deleted_accounts"]] for m in report["months"]],
    )
    _csv_section(w, "Status", ["Status", "Users"], [[k, v] for k, v in report["status_breakdown"].items()])
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def export_platform_report(report: dict, fmt: str) -> tuple[bytes, str, str]:
    year = report["year"]
    if fmt == "pdf":
        return _platform_pdf(report), MEDIA_TYPES["pdf"], f"homeflow-platform-report-{year}.pdf"
    if fmt == "xlsx":
        return _platform_xlsx(report), MEDIA_TYPES["xlsx"], f"homeflow-platform-report-{year}.xlsx"
    return _platform_csv(report), MEDIA_TYPES["csv"], f"homeflow-platform-report-{year}.csv"
