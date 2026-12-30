"""Income page – record regular salary, business income and additional household income.

Features:
- Toolbar: search input, +Add income button
- Table of income records for the selected period
- Add/Edit income modal (title, category, amount, income type, received date, description)
- Permission-checked: income.create / income.view

Prototype mapping:
- Top toolbar with search and add button
- Summary strip: Regular / Extra / Total
- Table with Date, Source, Type, Note, Amount, Actions
- Pill badges for income type (Regular / Extra)"""
from __future__ import annotations

from typing import Any, Optional

from PyQt6.QtCore import Qt, QDate, pyqtSlot
from PyQt6.QtWidgets import (  # type: ignore[attr-defined]
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QPushButton, QComboBox, QLineEdit, QTableWidget,
    QHeaderView, QAbstractItemView, QFrame,
)
from PyQt6.QtGui import QIcon

from app.services.income_service import IncomeService
from app.ui.widgets import (
    PillLabel,
    build_table,
    form_field,
    show_toast,
)
from app.utils.date_helpers import current_month, month_of


class IncomePage(QWidget):
    """Income record management page."""

    def __init__(self, ctx: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._actor = ctx.auth.current_user
        self._service: IncomeService = ctx.income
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

        self._search = QLineEdit()
        self._search.setPlaceholderText("Search income...")
        self._search.textChanged.connect(self._on_search_changed)
        toolbar.addWidget(QLabel(""))
        toolbar.addWidget(self._search, 1)

        self._add_btn = QPushButton("+ Add income")
        self._add_btn.clicked.connect(self._on_add_income)
        toolbar.addWidget(self._add_btn)

        # Summary strip (Regular / Extra / Total)
        self._lbl_regular = QLabel("Regular income Rs. 0")
        self._lbl_extra = QLabel("Extra income Rs. 0")
        self._lbl_total = QLabel("Total income Rs. 0")
        for lbl in (self._lbl_regular, self._lbl_extra, self._lbl_total):
            lbl.setObjectName("summarySmall")
            lbl.setStyleSheet(
                f"color: {__import__('app.ui.theme').themed_palette('muted')} ; font-size: 11px; font-weight: 600;"
            )
        toolbar.addWidget(self._lbl_regular)
        toolbar.addWidget(self._lbl_extra)
        toolbar.addWidget(self._lbl_total)

        layout.addLayout(toolbar)

        # --- Income table ---
        self._tbl_income = build_table(
            columns=["received_date", "title", "category", "income_type", "amount", "actions"],
            headers=["Date", "Source", "Category", "Type", "Amount", "Actions"],
            stretch_columns=[1],
        )
        # Make amount column right-aligned
        from PyQt6.QtWidgets import QTableWidgetItem
        header = self._tbl_income.horizontalHeader()
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)  # amount stretches

        layout.addWidget(QLabel("Income records"))
        layout.addWidget(self._tbl_income, 1)  # stretch=1

    def _refresh(self) -> None:
        """Refresh the income page data for the current period."""
        if not self._actor:
            return
        period = self._ctx.period
        # List income for period
        try:
            records = self._service.list_income(self._actor, period, search=self._search.text().strip())
        except Exception as e:
            from app.ui.widgets import show_toast
            show_toast(self, f"Error loading income: {e}", tone="danger")
            records = []

        self._fill_table(records)
        # Update summary strip
        from decimal import Decimal
        from app.utils.formatters import format_money
        regular_total = Decimal("0")
        extra_total = Decimal("0")
        for r in records:
            if r.income_type == "regular":
                regular_total += Decimal(str(r.amount))
            else:
                extra_total += Decimal(str(r.amount))
        total = regular_total + extra_total
        self._lbl_regular.setText(f"Regular income {format_money(total)}")
        self._lbl_extra.setText(f"Extra income {format_money(extra_total)}")
        self._lbl_total.setText(f"Total income {format_money(total)}")

    def _fill_table(self, records: list[Any]) -> None:
        """Populate the income table."""
        from app.ui.widgets import PillLabel

        self._tbl_income.setRowCount(len(records))
        for row_idx, rec in enumerate(records):
            # received_date
            dt_item = self._tbl_income.item(row_idx, 0)
            if not dt_item:
                dt_item = self._tbl_income.setItem(row_idx, 0, QTableWidgetItem())
            dt_item.setText(rec.received_date[:10] if hasattr(rec, 'received_date') else "")

            # title / source
            title_item = self._tbl_income.item(row_idx, 1)
            if not title_item:
                title_item = self._tbl_income.setItem(row_idx, 1, QTableWidgetItem())
            title_item.setText(rec.title if hasattr(rec, 'title') else "")

            # category
            cat_item = self._tbl_income.item(row_idx, 2)
            if not cat_item:
                cat_item = self._tbl_income.setItem(row_idx, 2, QTableWidgetItem())
            cat_item.setText(rec.category_name if hasattr(rec, 'category_name') else "")

            # income_type pill
            kind = rec.income_type.capitalize()  # Regular / Extra
            pill = QLabel(kind)
            pill.setProperty("pill", kind.lower())
            # Style pill
            if kind == "Regular":
                pill.setStyleSheet("background: #eaf7f1; color: #14845d; border-radius: 11px; padding: 3px 9px; font-size: 10.5px; font-weight: 700;")
            elif kind == "Extra":
                pill.setStyleSheet("background: #fff4df; color: #a66b13; border-radius: 11px; padding: 3px 9px; font-size: 10.5px; font-weight: 700;")

            cell = self._tbl_income.cellWidget(row_idx, 3)
            if cell is None:
                self._tbl_income.setCellWidget(row_idx, 3, pill)
            else:
                self._tbl_income.setCellWidget(row_idx, 3, pill)

            # amount
            amt_item = self._tbl_income.item(row_idx, 4)
            if not amt_item:
                amt_item = self._tbl_income.setItem(row_idx, 4, QTableWidgetItem())
            from app.utils.formatters import format_money
            amt_item.setText(format_money(Decimal(str(rec.amount))))

            # actions (Edit/Delete mini-buttons)
            from PyQt6.QtWidgets import QWidget as QW
            act_btns = QW()
            act_layout = QHBoxLayout(act_btns)
            act_layout.setContentsMargins(0, 0, 0, 0)
            act_layout.setSpacing(4)
            btn_edit = QPushButton("Edit")
            btn_edit.setProperty("variant", "soft")
            btn_edit.setStyleSheet(
                "QPushButton[variant='soft'] { background: #eef3ff; color: #3867e8; border-color: #e0e8ff; padding: 4px 6px; font-size: 10px; font-weight: 600; }"
            )
            btn_edit.clicked.connect(lambda _, r=rec: self._on_edit(r))
            act_layout.addWidget(btn_edit)
            btn_delete = QPushButton("Del")
            btn_delete.setProperty("variant", "danger")
            btn_delete.setStyleSheet(
                "QPushButton[variant='danger'] { color: #df5b62; }"
            )
            btn_delete.clicked.connect(lambda _, r=rec: self._on_delete(r))
            act_layout.addWidget(btn_delete)
            act_layout.addStretch()
            self._tbl_income.setCellWidget(row_idx, 5, act_btns)

        if not records:
            self._tbl_income.setRowCount(1)
            empty = self._tbl_income.item(0, 0)
            if not empty:
                empty = self._tbl_income.setItem(0, 0, QTableWidgetItem())
            empty.setText("No income records found")
            for c in range(6):
                self._tbl_income.setSpan(0, c, 1, 1)

    def _on_search_changed(self, text: str) -> None:
        self._refresh()

    def _on_add_income(self) -> None:
        from app.ui.widgets import PasswordPromptDialog
        # Simple add: open a prompt-like form
        # For prototype, just show toast; real form would be a dialog
        show_toast(self, "Add income feature - record new income source", tone="info")

    def _on_edit(self, rec: Any) -> None:
        show_toast(self, f"Edit income: {rec.title}", tone="info")

    def _on_delete(self, rec: Any) -> None:
        from app.ui.widgets import confirm_dialog
        dlg = confirm_dialog(
            self,
            "Delete income",
            f"Are you sure you want to delete income record '{rec.title}'?",
        )
        if dlg:
            # TODO: call self._service.delete_income(self._actor, rec.id)
            show_toast(self, "Delete simulated (not connected to service)", tone="info")

    def touch_activity(self) -> None:
        """Called from MainWindow on user interaction."""
        pass