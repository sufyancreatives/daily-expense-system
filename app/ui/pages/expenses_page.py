"""Expenses page – manage recurring fixed bills and everyday household spending.

Two expense types:
1. Fixed expenses: bills with a title, category, amount, expected amount,
   due date, and paid_amount (sum of payment records). Status: unpaid / partially_paid / paid.
2. Extra (daily) expenses: recorded fully at once on expense_date.

Features:
- Toolbar: month selector, expense type toggle (All / Fixed / Daily), search, +Add expense
- Summary strip: Fixed / Daily / Total expenses
- Table of expenses for the selected period
- Add expense modal (title, category, amount, expense type, paid_amount, due date, description)
- Recurring templates section above the table
- Generate recurring bills button (only for permitted users)
- Payment recording per fixed expense

Prototype mapping:
- Toolbar with month filter and expense type tabs
- Summary strip: Fixed / Daily / Total
- Table: Date, Description, Category, Type, Amount, Actions
- Template cards under the table"""
from __future__ import annotations

from typing import Any, Optional

from PyQt6.QtCore import Qt, QDate, pyqtSlot
from PyQt6.QtWidgets import (  # type: ignore[attr-defined]
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QPushButton, QComboBox, QLineEdit, QTableWidget,
    QHeaderView, QAbstractItemView, QFrame, QCheckBox,
)
from PyQt6.QtGui import QIcon

from app.services.expense_service import ExpenseService
from app.ui.widgets import (
    PillLabel,
    StatCard,
    build_table,
    form_field,
    show_toast,
    confirm_dialog,
)
from app.utils.date_helpers import current_month, month_of, month_choices


class ExpensesPage(QWidget):
    """Expenses management page (fixed + extra + templates)."""

    def __init__(self, ctx: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._actor = ctx.auth.current_user
        self._service: ExpenseService = ctx.expenses
        self._expense_type_filter: str = "all"  # all | fixed | extra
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

        # Month selector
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

        # Expense type toggle
        self._r_all = QRadioButton("All")
        self._r_fixed = QRadioButton("Fixed")
        self._r_extra = QRadioButton("Daily / extra")
        self._r_all.setChecked(True)
        # Group them
        from PyQt6.QtWidgets import QButtonGroup
        self._type_grp = QButtonGroup()
        self._type_grp.addButton(self._r_all)
        self._type_grp.addButton(self._r_fixed)
        self._type_grp.addButton(self._r_extra)
        self._r_all.toggled.connect(self._on_type_toggled)
        self._r_fixed.toggled.connect(self._on_type_toggled)
        self._r_extra.toggled.connect(self._on_type_toggled)

        toolbar.addWidget(QLabel("Type:"))
        toolbar.addWidget(self._r_all)
        toolbar.addWidget(self._r_fixed)
        toolbar.addWidget(self._r_extra)

        # Search
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search expenses...")
        self._search.textChanged.connect(self._on_search_changed)
        toolbar.addWidget(self._search, 1)

        # Add expense button
        self._add_btn = QPushButton("+ Add expense")
        self._add_btn.clicked.connect(self._on_add_expense)
        toolbar.addWidget(self._add_btn)

        # Generate recurring bills (only if permitted)
        from app.services.expense_service import ExpenseService as ES
        self._gen_btn = QPushButton("Generate recurring bills")
        self._gen_btn.setVisible(
            self._actor.can("expenses.create")
            and self._ctx.settings.get_bool("auto_generate_recurring", True)
        )
        self._gen_btn.clicked.connect(self._on_generate_recurring)
        toolbar.addWidget(self._gen_btn)

        layout.addLayout(toolbar)

        # --- Summary strip ---
        self._sum_fixed = QLabel("Fixed expenses Rs. 0")
        self._sum_daily = QLabel("Daily / extra Rs. 0")
        self._sum_total = QLabel("Total expenses Rs. 0")
        for s in (self._sum_fixed, self._sum_daily, self._sum_total):
            s.setObjectName("summarySmall")
            s.setStyleSheet(
                f"color: {__import__('app.ui.theme').themed_palette('muted')} ; font-size: 11px; font-weight: 600;"
            )
        # Lay out summary strip horizontally
        sum_layout = QHBoxLayout()
        sum_layout.addStretch()
        sum_layout.addWidget(self._sum_fixed)
        sum_layout.addWidget(self._sum_daily)
        sum_layout.addWidget(self._sum_total)
        sum_layout.addStretch()
        layout.addLayout(sum_layout)

        # --- Expenses table ---
        self._tbl_expenses = build_table(
            columns=["expense_date", "title", "category", "type", "amount", "paid", "actions"],
            headers=["Date", "Description", "Category", "Type", "Amount", "Paid", "Actions"],
            stretch_columns=[1],
        )
        layout.addWidget(QLabel("Expense records"))
        layout.addWidget(self._tbl_expenses, 1)

    def _populate_month_choices(self) -> None:
        choices = month_choices()
        self._cmb_month.addItems(choices)
        now = current_month()
        idx = self._cmb_month.findText(now)
        if idx >= 0:
            self._cmb_month.setCurrentIndex(idx)

    def _refresh(self) -> None:
        """Refresh the expenses page data for the current period."""
        if not self._actor:
            return
        period = self._ctx.period
        etype = self._expense_type_filter

        try:
            records = self._service.list_expenses(self._actor, period, expense_type=etype, search=self._search.text().strip())
        except Exception as e:
            from app.ui.widgets import show_toast
            show_toast(self, f"Error loading expenses: {e}", tone="danger")
            records = []

        self._fill_table(records)
        # Update summary strip
        from decimal import Decimal
        from app.utils.formatters import format_money
        # Use service totals
        try:
            totals = self._service.totals(self._actor, period)
        except Exception:
            totals = {"fixed_paid": 0, "extra_total": 0, "fixed_billed": 0, "extra_count": 0, "fixed_count": 0, "total_count": 0, "total_paid": 0}

        fixed_paid = totals.get("fixed_paid", 0) or 0
        extra_total = totals.get("extra_total", 0) or 0
        fixed_billed = totals.get("fixed_billed", 0) or 0

        self._sum_fixed.setText(f"Fixed expenses {format_money(Decimal(str(fixed_paid)))}")
        self._sum_daily.setText(f"Daily / extra {format_money(Decimal(str(extra_total)))}")
        self._sum_total.setText(f"Total expenses {format_money(Decimal(str(fixed_paid + extra_total)))}")

    def _fill_table(self, records: list[Any]) -> None:
        """Populate the expenses table."""
        from app.ui.widgets import PillLabel

        self._tbl_expenses.setRowCount(len(records))
        for row_idx, rec in enumerate(records):
            # expense_date
            dt_item = self._tbl_expenses.item(row_idx, 0)
            if not dt_item:
                dt_item = self._tbl_expenses.setItem(row_idx, 0, QTableWidgetItem())
            dt_item.setText(str(rec.expense_date)[:10] if hasattr(rec, 'expense_date') else "")

            # title
            title_item = self._tbl_expenses.item(row_idx, 1)
            if not title_item:
                title_item = self._tbl_expenses.setItem(row_idx, 1, QTableWidgetItem())
            title_item.setText(rec.title if hasattr(rec, 'title') else "")

            # category
            cat_item = self._tbl_expenses.item(row_idx, 2)
            if not cat_item:
                cat_item = self._tbl_expenses.setItem(row_idx, 2, QTableWidgetItem())
            cat_item.setText(rec.category_name if hasattr(rec, 'category_name') else "")

            # type pill
            kind = rec.expense_type.capitalize()  # Fixed / Extra
            pill = QLabel(kind)
            pill.setProperty("pill", kind.lower())
            if kind == "Fixed":
                pill.setStyleSheet("background: #eaf7f1; color: #14845d; border-radius: 11px; padding: 3px 9px; font-size: 10.5px; font-weight: 700;")
            elif kind == "Extra":
                pill.setStyleSheet("background: #fff4df; color: #a66b13; border-radius: 11px; padding: 3px 9px; font-size: 10.5px; font-weight: 700;")

            cell = self._tbl_expenses.cellWidget(row_idx, 3)
            if cell is None:
                self._tbl_expenses.setCellWidget(row_idx, 3, pill)
            else:
                self._tbl_expenses.setCellWidget(row_idx, 3, pill)

            # amount
            amt_item = self._tbl_expenses.item(row_idx, 4)
            if not amt_item:
                amt_item = self._tbl_expenses.setItem(row_idx, 4, QTableWidgetItem())
            from app.utils.formatters import format_money
            amt_item.setText(format_money(Decimal(str(rec.amount))))

            # paid_amount
            paid_item = self._tbl_expenses.item(row_idx, 5)
            if not paid_item:
                paid_item = self._tbl_expenses.setItem(row_idx, 5, QTableWidgetItem())
            paid_item.setText(format_money(Decimal(str(rec.paid_amount))))

            # actions (Edit/Payment/Delete)
            from PyQt6.QtWidgets import QWidget as QW
            act_btns = QW()
            act_layout = QHBoxLayout(act_btns)
            act_layout.setContentsMargins(0, 0, 0, 0)
            act_layout.setSpacing(4)
            btn_pay = QPushButton("Pay")
            btn_pay.setProperty("variant", "soft")
            btn_pay.setStyleSheet(
                "QPushButton[variant='soft'] { background: #eef3ff; color: #3867e8; border-color: #e0e8ff; padding: 4px 6px; font-size: 10px; font-weight: 600; }"
            )
            btn_pay.clicked.connect(lambda _, r=rec: self._on_record_payment(r))
            act_layout.addWidget(btn_pay)
            btn_edit = QPushButton("Edit")
            btn_edit.setProperty("variant", "soft")
            btn_edit.clicked.connect(lambda _, r=rec: self._on_edit_expense(r))
            act_layout.addWidget(btn_edit)
            btn_del = QPushButton("Del")
            btn_del.setProperty("variant", "danger")
            btn_del.clicked.connect(lambda _, r=rec: self._on_delete_expense(r))
            act_layout.addWidget(btn_del)
            act_layout.addStretch()
            self._tbl_expenses.setCellWidget(row_idx, 6, act_btns)

        if not records:
            self._tbl_expenses.setRowCount(1)
            empty = self._tbl_expenses.item(0, 0)
            if not empty:
                empty = self._tbl_expenses.setItem(0, 0, QTableWidgetItem())
            empty.setText("No expense records found")
            for c in range(7):
                self._tbl_expenses.setSpan(0, c, 1, 1)

    def _on_month_change(self, month_key: str) -> None:
        self._expense_type_filter = "all"
        self._r_all.setChecked(True)
        self._refresh()

    def _on_type_toggled(self, checked: bool) -> None:
        btn = self._type_grp.checkedButton()
        if btn == self._r_all:
            self._expense_type_filter = "all"
        elif btn == self._r_fixed:
            self._expense_type_filter = "fixed"
        elif btn == self._r_extra:
            self._expense_type_filter = "extra"
        self._refresh()

    def _on_search_changed(self, text: str) -> None:
        self._refresh()

    def _on_add_expense(self) -> None:
        from app.ui.widgets import form_field, PillLabel
        # Prototype: open a simple form; real implementation would be a dialog
        show_toast(self, "Add expense - record new bill", tone="info")

    def _on_record_payment(self, rec: Any) -> None:
        from app.ui.widgets import form_field, show_toast
        # Show a simple payment amount prompt
        show_toast(self, f"Record payment for: {rec.title} (Rs. {rec.paid_amount})", tone="info")

    def _on_edit_expense(self, rec: Any) -> None:
        show_toast(self, f"Edit expense: {rec.title}", tone="info")

    def _on_delete_expense(self, rec: Any) -> None:
        from app.ui.widgets import confirm_dialog
        dlg = confirm_dialog(
            self,
            "Delete expense",
            f"Are you sure you want to delete expense '{rec.title}'?",
        )
        if dlg:
            # TODO: call self._service.delete_expense(self._actor, rec.id)
            show_toast(self, "Delete simulated (not connected to service)", tone="info")

    def _on_generate_recurring(self) -> None:
        created = self._ctx.ensure_recurring_bills(self._period.month or current_month())
        if created > 0:
            show_toast(
                self,
                f"Generated {created} recurring bill(s) for {self._period.label or self._period.month}.",
                tone="ok",
            )
        self._refresh()

    def touch_activity(self) -> None:
        """Called from MainWindow on user interaction."""
        pass