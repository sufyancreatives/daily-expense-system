"""Reports page – review cash flow and category-wise spending.

Report types (8 per architecture):
1. Income
2. Fixed expenses
3. Extra expenses
4. Borrowed money
5. Lent money
6. Repayments
7. Cash flow
8. Categories

Features:
- Toolbar: report month selector, Print, Export PDF, Export Excel
- Tab/list of report types
- Selected report displays in a detailed view
- PDF/Excel export with audit logging
- Preview HTML for QTextBrowser print

Prototype mapping:
- Toolbar: month select, Print button, Export buttons
- Report type selection (conceptual tab area)
- Summary stats at top
- Category breakdown
- Financial overview table
- Transactions table for selected month"""
from __future__ import annotations

from typing import Any, Optional

from PyQt6.QtCore import Qt, pyqtSlot
from PyQt6.QtWidgets import (  # type: ignore[attr-defined]
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QPushButton, QComboBox, QFrame,
)
from PyQt6.QtPrintSupport import QPrinter  # type: ignore[attr-defined]

from app.services.report_service import ReportService
from app.ui.widgets import show_toast, confirm_dialog
from app.utils.date_helpers import current_month, month_choices


class ReportsPage(QWidget):
    """Reports page with 8 report types and export capabilities."""

    def __init__(self, ctx: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._actor = ctx.auth.current_user
        self._service: ReportService = ctx.reports
        self._setup_ui()
        self._refresh()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # --- Toolbar ---
        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(12, 8, 12, 8)
        toolbar.setSpacing(8)

        # Report month selector
        self._cmb_month = QComboBox()
        self._cmb_month.setFixedWidth(150)
        self._populate_month_choices()
        now = current_month()
        idx = self._cmb_month.findText(now)
        if idx >= 0:
            self._cmb_month.setCurrentIndex(idx)
        self._cmb_month.currentTextChanged.connect(self._on_month_change)
        toolbar.addWidget(QLabel("Month:"))
        toolbar.addWidget(self._cmb_month)

        # Report type selection - buttons
        self._btn_income = QPushButton("Income")
        self._btn_fixed = QPushButton("Fixed expenses")
        self._btn_extra = QPushButton("Extra expenses")
        self._btn_borrowed = QPushButton("Borrowed")
        self._btn_lent = QPushButton("Lent")
        self._btn_repayments = QPushButton("Repayments")
        self._btn_cash_flow = QPushButton("Cash flow")
        self._btn_categories = QPushButton("Categories")

        # Initially highlight the first one
        self._current_report_type = "income"
        self._set_report_button_style(self._btn_income, selected=True)
        for btn in (self._btn_fixed, self._btn_extra, self._btn_borrowed, self._btn_lent,
                     self._btn_repayments, self._btn_cash_flow, self._btn_categories):
            btn.clicked.connect(lambda checked, t=btn.text().lower().replace(" ", "_"): self._on_report_type_selected(t))
            toolbar.add(btn)

        # Export buttons
        self._btn_print = QPushButton("Print")
        self._btn_print.setProperty("variant", "primary")
        self._btn_print.clicked.connect(self._on_print)
        toolbar.addWidget(self._btn_print)

        self._btn_pdf = QPushButton("Export PDF")
        self._btn_pdf.setProperty("variant", "soft")
        self._btn_pdf.clicked.connect(self._on_export_pdf)
        toolbar.addWidget(self._btn_pdf)

        self._btn_excel = QPushButton("Export Excel")
        self._btn_excel.setProperty("variant", "soft")
        self._btn_excel.clicked.connect(self._on_export_excel)
        toolbar.addWidget(self._btn_excel)

        layout.addLayout(toolbar)

        # --- Report content area ---
        # Will be filled dynamically based on selected report type
        self._content = QWidget()
        self._content_layout = QVBoxLayout(self._content)
        self._content_layout.setContentsMargins(12, 12, 12, 12)
        self._content_layout.setSpacing(8)
        layout.addWidget(self._content, 1)

    def _populate_month_choices(self) -> None:
        choices = month_choices()
        self._cmb_month.addItems(choices)
        now = current_month()
        idx = self._cmb_month.findText(now)
        if idx >= 0:
            self._cmb_month.setCurrentIndex(idx)

    def _refresh(self) -> None:
        """Refresh the reports page - load default report (income)."""
        if not self._actor:
            return
        self._on_report_type_selected("income")

    def _set_report_button_style(self, btn, selected: bool = False) -> None:
        # Simple style: change border/background to indicate selection
        if selected:
            btn.setStyleSheet(
                "QPushButton { background: #eef3ff; color: #3867e8; border: 1px solid #3867e8; border-radius: 9px; padding: 8px 14px; font-weight: 600; }"
                "QPushButton:hover { background: #d4e6f2; }"
            )
        else:
            btn.setStyleSheet(
                "QPushButton { background: transparent; color: #778198; border: none; padding: 8px 14px; }"
                "QPushButton:hover { color: #172033; }"
            )

    def _on_report_type_selected(self, report_type: str) -> None:
        """Load and display the selected report type."""
        self._current_report_type = report_type
        # Reset button styles
        for btn in (self._btn_income, self._btn_fixed, self._btn_extra, self._btn_borrowed,
                     self._btn_lent, self._btn_repayments, self._btn_cash_flow, self._btn_categories):
            self._set_report_button_style(btn, selected=(btn == getattr(self, f"_{'btn_'+report_type.replace('_','')}", None)))

        # Build the report document
        from app.utils.date_helpers import Period
        period = Period.for_month(self._cmb_month.currentText() or current_month())

        try:
            doc = self._service.build_report(self._actor, report_type, period)
        except Exception as e:
            from app.ui.widgets import show_toast
            show_toast(self, f"Error building report: {e}", tone="danger")
            return

        # Clear existing content
        for i in reversed range(self._content_layout.count()):
            w = self._content_layout.itemAt(i).widget()
            if w:
                w.setParent(None)

        # Display report summary at top
        summary_box = QFrame()
        summary_box.setStyleSheet(
            "QFrame { background: #f5f7fb; border: 1px solid #e8ecf3; border-radius: 10px; }"
        )
        summary_layout = QVBoxLayout(summary_box)

        # Title
        title_lbl = QLabel(doc.title)
        title_lbl.setObjectName("pageTitle")
        title_lbl.setStyleSheet(
            "font-size: 18px; font-weight: 800; color: #172033; margin: 4px 8px;"
        )
        summary_layout.addWidget(title_lbl)

        # Subtitle / period
        sub_lbl = QLabel(f"Period: {doc.subtitle} | Generated: {doc.generated_at} by {doc.generated_by}")
        sub_lbl.setObjectName("muted")
        sub_lbl.setStyleSheet("color: #778198; font-size: 11px; margin: 4px 8px;")
        summary_layout.addWidget(sub_lbl)

        # Summary list (key-value pairs)
        if doc.summary:
            sum_layout = QHBoxLayout()
            for label, formatted in doc.summary:
                lbl = QLabel(label + ": ")
                lbl.setStyleSheet("color: #172033; font-weight: 600; margin-right: 4px;")
                val = QLabel(formatted)
                val.setStyleSheet("color: #3867e8;")
                sum_layout.addWidget(lbl)
                sum_layout.addWidget(val)
            sum_layout.addStretch()
            summary_layout.addLayout(sum_layout)

        # Sections (tables)
        for section in doc.sections:
            table_frame = QFrame()
            table_frame.setStyleSheet(
                "QFrame { background: #ffffff; border: 1px solid #e8ecf3; border-radius: 8px; }"
            )
            table_layout = QVBoxLayout(table_frame)

            # Section title
            if section.title:
                st = QLabel(section.title)
                st.setStyleSheet("font-size: 13px; font-weight: 700; color: #172033; padding: 4px 8px;")
                table_layout.addWidget(st)

            # Create a table
            from PyQt6.QtWidgets import QTableWidget, QHeaderView, QTableWidgetItem
            tbl = QTableWidget()
            tbl.setColumnCount(len(section.columns))
            tbl.setHorizontalHeaderLabels(section.columns)
            tbl.horizontalHeader().setStyleSheet(
                "QHeaderView { background: #fbfcfe; color: #778198; padding: 9px 10px; border: none; font-size: 11px; font-weight: 700; }"
            )
            tbl.setRowCount(len(section.rows))

            for row_idx, row in enumerate(section.rows):
                for col_idx, cell_text in enumerate(row):
                    item = QTableWidgetItem(str(cell_text))
                    item.setTextAlignment(16384 if col_idx >= 3 else 0)  # right-align from col 3 onward
                    tbl.setItem(row_idx, col_idx, item)

            # totals row if present
            if section.totals and len(section.totals) > 0:
                total_row = len(section.rows)
                tbl.setRowCount(total_row + 1)
                for col_idx, tot in enumerate(section.totals):
                    item = QTableWidgetItem(str(tot))
                    item.setTextAlignment(16384)
                    tbl.setItem(total_row, col_idx, item)

            table_layout.addWidget(tbl)
            self._content_layout.addWidget(table_frame)

        # Notes
        if doc.notes:
            for note in doc.notes:
                note_lbl = QLabel(f"Note: {note}")
                note_lbl.setObjectName("muted")
                note_lbl.setStyleSheet("color: #778198; font-size: 11px; margin: 4px 8px;")
                self._content_layout.addWidget(note_lbl)

        # Add summary box to content
        self._content_layout.addWidget(summary_box, 0)

        # Spacer
        self._content_layout.addStretch(1)

    def _on_month_change(self, month_key: str) -> None:
        self._refresh()

    def _on_print(self) -> None:
        from PyQt6.QtPrintSupport import QTextDocumentWriter
        # In a full app, we'd print the preview; for prototype, just toast
        show_toast(self, "Print selected (prototype)", tone="info")

    def _on_export_pdf(self) -> None:
        from app.ui.widgets import show_toast
        show_toast(self, "Export PDF initiated (prototype)", tone="info")

    def _on_export_excel(self) -> None:
        from app.ui.widgets import show_toast
        show_toast(self, "Export Excel initiated (prototype)", tone="info")

    def _populate_month_choices(self) -> None:
        choices = month_choices()
        self._cmb_month.addItems(choices)
        now = current_month()
        idx = self._cmb_month.findText(now)
        if idx >= 0:
            self._cmb_month.setCurrentIndex(idx)

    def touch_activity(self) -> None:
        """Called from MainWindow on user interaction."""
        pass