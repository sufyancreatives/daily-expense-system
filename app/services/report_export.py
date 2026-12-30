"""Render :class:`~app.services.report_service.ReportDocument` to PDF, Excel and HTML."""
from __future__ import annotations

import html
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.utils.formatters import format_number


def _pdf_text(value) -> str:
    """Make text safe for the built-in WinAnsi PDF fonts."""
    text = str(value)
    replacements = {
        "\u2212": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2019": "'",
        "\u2018": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u00a0": " ",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return text


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return format_number(value)
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return str(value)


# --------------------------------------------------------------------------- PDF
def write_pdf(doc, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    brand = colors.HexColor("#3867e8")
    ink = colors.HexColor("#172033")
    muted = colors.HexColor("#778198")
    line = colors.HexColor("#dfe5ef")
    zebra = colors.HexColor("#f7f9fc")
    soft = colors.HexColor("#eef3ff")

    title_style = ParagraphStyle(
        "ReportTitle", fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=ink, spaceAfter=2
    )
    sub_style = ParagraphStyle("ReportSub", fontName="Helvetica", fontSize=9.5, leading=13, textColor=muted)
    heading_style = ParagraphStyle(
        "ReportHeading", fontName="Helvetica-Bold", fontSize=12, leading=15, textColor=brand,
        spaceBefore=14, spaceAfter=6,
    )
    cell_style = ParagraphStyle("ReportCell", fontName="Helvetica", fontSize=8.5, leading=11, textColor=ink)
    head_cell_style = ParagraphStyle(
        "ReportHeadCell", fontName="Helvetica-Bold", fontSize=8, leading=10, textColor=colors.white
    )
    total_style = ParagraphStyle("ReportTotalCell", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=ink)
    note_style = ParagraphStyle("ReportNote", fontName="Helvetica", fontSize=8.5, leading=12, textColor=muted)
    section_note_style = ParagraphStyle(
        "ReportSectionNote", fontName="Helvetica-Oblique", fontSize=8, leading=11, textColor=muted, spaceAfter=4
    )

    page_width, _ = A4
    margin = 16 * mm
    available = page_width - 2 * margin
    story: list = []

    story.append(Paragraph(_pdf_text(doc.title), title_style))
    story.append(
        Paragraph(
            _pdf_text(f"{doc.household}  |  {doc.subtitle}  |  Generated {doc.generated_at} by {doc.generated_by}"),
            sub_style,
        )
    )
    story.append(Spacer(1, 8))
    story.append(Table([[""]], colWidths=[available], rowHeights=[2], style=TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), brand),
        ("LINEBELOW", (0, 0), (-1, -1), 0, brand),
    ])))
    story.append(Spacer(1, 10))

    # Summary grid: three label/value pairs per row
    summary_cells: list[list] = []
    pair = []
    for label, value in doc.summary:
        pair.extend(
            [
                Paragraph(_pdf_text(label), ParagraphStyle("sumL", parent=cell_style, textColor=muted)),
                Paragraph(_pdf_text(str(value)), ParagraphStyle("sumV", parent=cell_style, fontName="Helvetica-Bold", fontSize=9.5)),
            ]
        )
        if len(pair) == 6:
            summary_cells.append(pair)
            pair = []
    if pair:
        while len(pair) < 6:
            pair.append("")
        summary_cells.append(pair)
    if summary_cells:
        col_w = available / 6.0
        summary_table = Table(summary_cells, colWidths=[col_w * 0.95, col_w * 1.05] * 3)
        summary_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f5f7fb")),
                    ("BOX", (0, 0), (-1, -1), 0.6, line),
                    ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#e8ecf3")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(summary_table)

    for section in doc.sections:
        story.append(Paragraph(_pdf_text(section.title), heading_style))
        if getattr(section, "note", None):
            story.append(Paragraph(_pdf_text(section.note), section_note_style))
        aligns = section.aligns or ["left"] * len(section.columns)
        header_row = [Paragraph(_pdf_text(col), head_cell_style) for col in section.columns]
        table_rows = [header_row]
        right_cols = [index for index, a in enumerate(aligns) if a == "right"]
        for row in section.rows:
            rendered = []
            for index, value in enumerate(row):
                if index in right_cols and _is_number(value):
                    rendered.append(_pdf_text(format_number(value)))
                else:
                    rendered.append(Paragraph(_pdf_text(_cell_text(value)), cell_style))
            table_rows.append(rendered)
        if section.totals is not None:
            totals_row = []
            for index, value in enumerate(section.totals):
                text = _pdf_text(format_number(value)) if (index in right_cols and _is_number(value)) else _pdf_text(_cell_text(value))
                totals_row.append(Paragraph(text, total_style))
            table_rows.append(totals_row)
        if not section.rows:
            table_rows.append([Paragraph("No records for this period.", cell_style)] + [""] * (len(section.columns) - 1))

        weights = []
        for index, align in enumerate(aligns):
            if align == "right":
                weights.append(0.72)
            else:
                max_len = max(
                    [len(str(section.columns[index]))]
                    + [len(_cell_text(row[index])) for row in section.rows[:60] if index < len(row)]
                )
                weights.append(min(2.1, max(0.75, max_len / 16.0)))
        total_weight = sum(weights)
        col_widths = [available * w / total_weight for w in weights]

        pdf_table = Table(table_rows, colWidths=col_widths, repeatRows=1)
        style = [
            ("BACKGROUND", (0, 0), (-1, 0), brand),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("LINEBELOW", (0, 0), (-1, -1), 0.4, line),
        ]
        for r in range(1, len(table_rows)):
            if r % 2 == 0:
                style.append(("BACKGROUND", (0, r), (-1, r), zebra))
        if section.totals is not None and section.rows:
            style.append(("BACKGROUND", (0, len(table_rows) - 1), (-1, len(table_rows) - 1), soft))
            style.append(("LINEABOVE", (0, len(table_rows) - 1), (-1, len(table_rows) - 1), 0.6, brand))
        for index in right_cols:
            style.append(("ALIGN", (index, 1), (index, -1), "RIGHT"))
        pdf_table.setStyle(TableStyle(style))
        story.append(pdf_table)

    if doc.notes:
        story.append(Paragraph("Notes", heading_style))
        for note in doc.notes:
            story.append(Paragraph(_pdf_text(f"- {note}"), note_style))
            story.append(Spacer(1, 2))

    def _footer(canvas, document):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(muted)
        footer = _pdf_text(f"{doc.household} | {doc.title} | {doc.subtitle}")
        canvas.drawString(margin, 9 * mm, footer)
        canvas.drawRightString(page_width - margin, 9 * mm, f"Page {document.page}")
        canvas.restoreState()

    document = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=14 * mm,
        bottomMargin=16 * mm,
        title=_pdf_text(doc.title),
        author="HomeFlow",
    )
    document.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return path


# ------------------------------------------------------------------------- Excel
def write_excel(doc, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Report"
    ws.sheet_view.showGridLines = False

    brand = "3867E8"
    ink = "172033"
    muted = "778198"
    line = Side(style="thin", color="DFE5EF")
    head_fill = PatternFill("solid", fgColor=brand)
    total_fill = PatternFill("solid", fgColor="EEF3FF")
    zebra_fill = PatternFill("solid", fgColor="F7F9FC")

    def put(row: int, col: int, value, *, bold=False, color=ink, size=10, fill=None,
            number_format=None, right=False, top_border=False, wrap=False):
        cell = ws.cell(row=row, column=col)
        cell.value = value
        if isinstance(value, str):
            cell.data_type = "s"  # never let text be interpreted as a formula
        cell.font = Font(name="Calibri", size=size, bold=bold, color=color)
        cell.alignment = Alignment(
            horizontal="right" if right else "left", vertical="center", wrap_text=wrap
        )
        if fill:
            cell.fill = fill
        if number_format:
            cell.number_format = number_format
        if top_border:
            cell.border = Border(top=Side(style="thin", color=brand), bottom=line)
        return cell

    widths: dict[int, int] = {}

    def track(col: int, text: str):
        widths[col] = max(widths.get(col, 10), min(48, len(str(text)) + 3))

    ws.cell(row=1, column=1, value=doc.title).font = Font(name="Calibri", size=16, bold=True, color=ink)
    track(1, doc.title)
    put(2, 1, f"{doc.household}  |  {doc.subtitle}", color=muted, size=10)
    put(3, 1, f"Generated {doc.generated_at} by {doc.generated_by}", color=muted, size=9)

    row = 5
    for index, (label, value) in enumerate(doc.summary):
        r = row + index // 3
        c = 1 + (index % 3) * 2
        put(r, c, label, color=muted, size=9.5)
        put(r, c + 1, value, bold=True, size=10, fill=total_fill)
    summary_rows = (len(doc.summary) + 2) // 3 if doc.summary else 0
    row = row + summary_rows + 2

    for section in doc.sections:
        put(row, 1, section.title, bold=True, size=12, color=brand)
        row += 1
        if getattr(section, "note", None):
            put(row, 1, section.note, color=muted, size=9)
            row += 1
        aligns = section.aligns or ["left"] * len(section.columns)
        for c_index, column in enumerate(section.columns, start=1):
            cell = put(row, c_index, column, bold=True, color="FFFFFF", size=9.5, fill=head_fill,
                       right=aligns[c_index - 1] == "right")
            cell.border = Border(bottom=Side(style="thin", color=brand))
            track(c_index, column)
        row += 1
        for r_index, values in enumerate(section.rows):
            for c_index, value in enumerate(values, start=1):
                right = aligns[c_index - 1] == "right"
                fill = zebra_fill if r_index % 2 == 1 else None
                if _is_number(value) and right:
                    put(row, c_index, float(value), number_format="#,##0.00", right=True, fill=fill)
                    track(c_index, format_number(value))
                else:
                    put(row, c_index, value, right=False, fill=fill, wrap=len(str(value)) > 40)
                    track(c_index, str(value))
            row += 1
        if section.totals is not None:
            for c_index, value in enumerate(section.totals, start=1):
                right = aligns[c_index - 1] == "right"
                if _is_number(value) and right:
                    put(row, c_index, float(value), bold=True, number_format="#,##0.00", right=True,
                        fill=total_fill, top_border=True)
                else:
                    put(row, c_index, value, bold=True, fill=total_fill, top_border=True)
            row += 1
        if not section.rows:
            put(row, 1, "No records for this period.", color=muted)
            row += 1
        row += 2

    if doc.notes:
        put(row, 1, "Notes", bold=True, size=12, color=brand)
        row += 1
        for note in doc.notes:
            put(row, 1, f"- {note}", color=muted, size=9)
            row += 1

    for c_index, width in widths.items():
        ws.column_dimensions[get_column_letter(c_index)].width = max(12, min(60, width))
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToHeight = 0

    wb.save(str(path))
    return path


# -------------------------------------------------------------------------- HTML
def render_html(doc) -> str:
    """HTML used for the in-app preview and for printing via QTextDocument."""
    esc = html.escape

    def fmt(value):
        if isinstance(value, float):
            return esc(format_number(value))
        return esc(_cell_text(value))

    parts: list[str] = []
    parts.append(
        """
        <html><head><meta charset="utf-8"><style>
        body { font-family: 'Segoe UI', Arial, sans-serif; color: #172033; font-size: 10pt; }
        h1 { font-size: 18pt; margin: 0 0 2px 0; }
        .sub { color: #778198; font-size: 9pt; margin-bottom: 10px; }
        h2 { color: #3867e8; font-size: 12pt; margin: 16px 0 4px 0; }
        .note { color: #778198; font-size: 8.5pt; font-style: italic; margin: 2px 0 6px 0; }
        table { border-collapse: collapse; width: 100%; margin-bottom: 6px; }
        th { background-color: #3867e8; color: #ffffff; text-align: left; padding: 5px 6px; font-size: 8.5pt; }
        td { padding: 4px 6px; border-bottom: 1px solid #dfe5ef; font-size: 9pt; }
        td.right, th.right { text-align: right; }
        tr.total td { font-weight: bold; background-color: #eef3ff; border-top: 1px solid #3867e8; }
        td.empty { color: #778198; padding: 10px 6px; }
        table.summary td { background-color: #f5f7fb; border: 1px solid #e8ecf3; padding: 6px 8px; }
        table.summary td.label { color: #778198; font-size: 8.5pt; }
        table.summary td.value { font-weight: bold; }
        .foot { color: #778198; font-size: 8pt; margin-top: 14px; }
        </style></head><body>
        """
    )
    parts.append(f"<h1>{esc(doc.title)}</h1>")
    parts.append(
        f'<div class="sub">{esc(doc.household)} &nbsp;|&nbsp; {esc(doc.subtitle)} '
        f"&nbsp;|&nbsp; Generated {esc(doc.generated_at)} by {esc(doc.generated_by)}</div>"
    )
    if doc.summary:
        parts.append('<table class="summary">')
        cells = list(doc.summary)
        for start in range(0, len(cells), 3):
            chunk = cells[start:start + 3]
            parts.append("<tr>" + "".join(
                f'<td class="label">{esc(label)}</td><td class="value">{esc(str(value))}</td>'
                for label, value in chunk
            ) + "</tr>")
        parts.append("</table>")
    for section in doc.sections:
        parts.append(f"<h2>{esc(section.title)}</h2>")
        if getattr(section, "note", None):
            parts.append(f'<div class="note">{esc(section.note)}</div>')
        aligns = section.aligns or ["left"] * len(section.columns)
        parts.append("<table><tr>")
        for index, column in enumerate(section.columns):
            cls = ' class="right"' if aligns[index] == "right" else ""
            parts.append(f"<th{cls}>{esc(column)}</th>")
        parts.append("</tr>")
        if not section.rows:
            parts.append(f'<tr><td class="empty" colspan="{len(section.columns)}">No records for this period.</td></tr>')
        for row in section.rows:
            parts.append("<tr>")
            for index, value in enumerate(row):
                cls = ' class="right"' if (index < len(aligns) and aligns[index] == "right") else ""
                parts.append(f"<td{cls}>{fmt(value)}</td>")
            parts.append("</tr>")
        if section.totals is not None:
            parts.append('<tr class="total">')
            for index, value in enumerate(section.totals):
                cls = ' class="right"' if (index < len(aligns) and aligns[index] == "right") else ""
                parts.append(f"<td{cls}>{fmt(value)}</td>")
            parts.append("</tr>")
        parts.append("</table>")
    if doc.notes:
        parts.append("<h2>Notes</h2>")
        for note in doc.notes:
            parts.append(f'<div class="note">- {esc(note)}</div>')
    parts.append('<div class="foot">Generated by HomeFlow - Home Expense Manager. Amounts in PKR (Rs.).</div>')
    parts.append("</body></html>")
    return "".join(parts)
