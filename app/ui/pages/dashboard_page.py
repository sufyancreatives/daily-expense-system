"""Dashboard page – matches the prototype layout:

- 4 stat cards (total income, total expenses, remaining balance, outstanding udhar)
- Two-column layout:
  * Left: Income vs expenses bar chart (matplotlib FigureCanvasQTAgg)
  * Right: Expense breakdown pie/donut chart
- Recent transactions table at the bottom

Key features:
- Permission-filtered: dashboard.view required
- Period selector drives all data
- Inactivity touch wired through parent MainWindow
- Auto-recurring bill generation button"""
from __future__ import annotations

from typing import Any, Optional

from PyQt6.QtCore import Qt, QDate, pyqtSlot
from PyQt6.QtWidgets import (  # type: ignore[attr-defined]
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QPushButton, QComboBox, QFrame, QScrollArea,
)
from PyQt6.QtChart import QChart, QChartView, QBarSet, QBarSeries, QBarCategoryAxis, QPieSeries, QPieSlice  # type: ignore[attr-defined]
from matplotlib.figure import Figure
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas  # type: ignore[attr-defined]

from app.utils.date_helpers import current_month, month_label, month_choices
from app.ui.widgets import (
    StatCard,
    InfoTile,
    build_table,
    PillLabel,
    show_toast,
)
from app.services.dashboard_service import DashboardService
from app.services.auth_service import AuthService


class DashboardPage(QWidget):
    """Main dashboard matching the HTML prototype layout."""

    def __init__(self, ctx: Any, period: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._period = period
        self._actor = ctx.auth.current_user
        self._setup_ui()
        self._refresh()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # --- Top stat cards row (4 cards) ---
        stats_bar = QHBoxLayout()
        stats_bar.setContentsMargins(12, 8, 12, 8)
        stats_bar.setSpacing(12)

        # Income card
        self._card_income = StatCard(
            title="Total income",
            value="Rs. 0",
            foot="Income recorded this month",
            foot_tone="green",
        )
        stats_bar.addWidget(self._card_income)

        # Expenses card
        self._card_expense = StatCard(
            title="Total expenses",
            value="Rs. 0",
            foot="Fixed + daily expenses",
        )
        stats_bar.addWidget(self._card_expense)

        # Balance card
        self._card_balance = StatCard(
            title="Remaining balance",
            value="Rs. 0",
            foot="Income minus expenses",
        )
        stats_bar.addWidget(self._card_balance)

        # Udhar card
        self._card_udhar = StatCard(
            title="Outstanding udhar",
            value="Rs. 0",
            foot="Money you still owe",
        )
        stats_bar.addWidget(self._card_udhar)

        layout.addLayout(stats_bar)

        # --- Period selector ---
        sel = QHBoxLayout()
        self._cmb_month = QComboBox()
        self._cmb_month.setFixedWidth(180)
        self._populate_month_choices()
        # select current month
        now = current_month()
        idx = self._cmb_month.findText(now)
        if idx >= 0:
            self._cmb_month.setCurrentIndex(idx)
        self._cmb_month.currentTextChanged.connect(self._on_month_change)
        sel.addWidget(QLabel("Month:"))
        sel.addWidget(self._cmb_month)

        # Generate recurring bills button (only for permitted users)
        from PyQt6.QtWidgets import QPushButton
        self._btn_recur = QPushButton("Generate recurring bills")
        self._btn_recur.setVisible(
            self._actor.can("expenses.create")
            and self._ctx.settings.get_bool("auto_generate_recurring", True)
        )
        self._btn_recur.clicked.connect(self._on_generate_recurring)
        sel.addWidget(self._btn_recur)

        layout.addLayout(sel)

        # --- Two-column content: charts left, breakdown right ---
        content = QHBoxLayout()
        content.setContentsMargins(12, 8, 12, 8)
        content.setSpacing(12)

        # --- Left: Income vs Expenses bar chart ---
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(6)

        self._fig_income = Figure(figsize=(4.5, 2.8), dpi=70)
        self._ax_income = self._fig_income.add_subplot(111)
        self._canvas_income = FigureCanvas(self._fig_income)

        left.addWidget(QLabel("Income vs expenses"))
        left.addWidget(self._canvas_income)

        # --- Right: Expense breakdown (pie) ---
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(6)

        self._fig_pie = Figure(figsize=(3.4, 2.8), dpi=70)
        self._ax_pie = self._fig_pie.add_subplot(111)
        self._canvas_pie = FigureCanvas(self._fig_pie)

        right.addWidget(QLabel("Expense breakdown"))
        right.addWidget(self._canvas_pie)

        content.addLayout(left, 1)
        content.addLayout(right, 1)

        layout.addLayout(content, 1)

        # --- Recent transactions table ---
        self._tbl_recent = build_table(
            columns=["date", "description", "category", "type", "amount"],
            headers=["Date", "Description", "Category", "Type", "Amount"],
            stretch_columns=[1],
        )
        # Style the "type" column with pill labels
        layout.addWidget(QLabel("Recent transactions"))
        layout.addWidget(self._tbl_recent, 0)  # stretch=0 means fixed-ish; layout manages

    def _populate_month_choices(self) -> None:
        choices = month_choices()
        self._cmb_month.addItems(choices)
        now = current_month()
        idx = self._cmb_month.findText(now)
        if idx >= 0:
            self._cmb_month.setCurrentIndex(idx)

    def _refresh(self) -> None:
        """Refresh all dashboard data for the current period."""
        if not self._actor:
            return
        self._ctx.period = self._period
        # 1. Overview / stats
        overview = self._ctx.dashboard.get_overview(self._actor, self._period)

        # 2. Stat cards
        from decimal import Decimal
        self._card_income.setValue(overview.get("income_total", 0))
        self._card_expense.setValue(overview.get("expense_total", 0))
        balance = overview.get("available_balance", 0) or 0
        # remaining = income - expenses - loan_repayments made (net cash flow already computed)
        self._card_balance.setValue(balance)
        udhar = overview.get("outstanding_borrowed", 0) or 0
        self._card_udhar.setValue(udhar)

        # 3. Charts
        self._redraw_charts(overview)

        # 4. Recent transactions table
        recent = self._ctx.dashboard.recent_transactions(self._actor, self._period, limit=7)
        self._fill_recent_table(recent)

    def _redraw_charts(self, overview: dict) -> None:
        """Draw the bar chart (income vs expense) and pie (category breakdown)."""
        from decimal import Decimal
        from app.utils.formatters import format_money

        # Income vs expenses bar chart (monthly trend style from prototype)
        # We'll use the trend data from dashboard
        try:
            trend = self._ctx.dashboard.trend(self._actor, self._period, months=6)
        except Exception:
            trend = []

        ax = self._ax_income
        ax.clear()
        if trend:
            months = [t.get("month", "")[:7] for t in trend]  # simplified
            incomes = [t.get("income_regular", 0) + t.get("income_extra", 0) for t in trend]
            expenses = []
            for t in trend:
                ev = t.get("fixed_paid", 0) + t.get("extra_total", 0)
                expenses.append(ev)
            # Bar chart
            bar_width = 0.35
            indices = range(len(months))
            ax.bar(
                [i - bar_width / 2 for i in indices],
                [float(x) for x in incomes],
                width=bar_width,
                label="Income",
                color="#9eb5fa",
            )
            ax.bar(
                [i + bar_width / 2 for i in indices],
                [float(x) for x in expenses],
                width=bar_width,
                label="Expenses",
                color="#426be5",
            )
            ax.set_xticks(indices)
            ax.set_xticklabels([month_label(m) for m in months], rotation=45, fontsize=7)
            ax.set_ylabel("RS.")
            ax.set_title("Income vs Expenses (Last 6 Months)")
            ax.legend(loc="upper right", fontsize=6)
        else:
            ax.text(0.5, 0.5, "No data for selected period", ha="center", va="center")
            ax.set_title("Income vs Expenses")

        self._fig_income.tight_layout()
        self._canvas_income.draw()

        # --- Pie chart: expense breakdown by category ---
        try:
            breakdown = self._ctx.dashboard.category_breakdown(self._actor, self._period)
        except Exception:
            breakdown = []

        ax2 = self._ax_pie
        ax2.clear()
        if breakdown:
            labels = [b["name"] for b in breakdown]
            sizes = [float(b["amount"]) for b in breakdown]
            # Explode the largest slice
            max_idx = max(range(len(sizes)), key=lambda i: sizes[i])
            explode = [0.05 if i == max_idx else 0 for i in range(len(sizes))]
            ax2.pie(
                sizes,
                labels=labels,
                autopct="%1.1f%%",
                startangle=90,
                explode=explode,
                colors=["#9eb5fa", "#426be5", "#15966a", "#d58a22", "#df5b62"],
            )
            ax2.set_title("Expense by Category")
        else:
            ax2.text(0.5, 0.5, "No expense data", ha="center", va="center")

        self._fig_pie.tight_layout()
        self._canvas_pie.draw()

    def _fill_recent_table(self, items: list[dict]) -> None:
        """Populate the recent transactions table."""
        from app.ui.widgets import PillLabel

        self._tbl_recent.setRowCount(len(items))
        for row_idx, item in enumerate(items):
            # Date
            dt_item = self._tbl_recent.item(row_idx, 0)
            if not dt_item:
                dt_item = self._tbl_recent.setItem(row_idx, 0, QTableWidgetItem())
            dt_item.setText(item.get("date", "")[:10] if item.get("date") else "")

            # Description
            desc_item = self._tbl_recent.item(row_idx, 1)
            if not desc_item:
                desc_item = self._tbl_recent.setItem(row_idx, 1, QTableWidgetItem())
            desc_item.setText(item.get("description", ""))

            # Category
            cat_item = self._tbl_recent.item(row_idx, 2)
            if not cat_item:
                cat_item = self._tbl_recent.setItem(row_idx, 2, QTableWidgetItem())
            cat_item.setText(item.get("category", ""))

            # Type pill
            kind = item.get("kind", "")
            pill = QLabel(kind.capitalize())
            pill.setProperty("pill", kind.lower())
            from app.ui.theme import build_stylesheet, current_theme
            qss = build_stylesheet(current_theme())
            pill.setStyleSheet(qss)  # fallback; object-name pill=... handled elsewhere
            # Set text color based on kind
            kind_lower = kind.lower()
            if kind_lower == "income":
                pill.setStyleSheet("background: #eaf7f1; color: #14845d; border-radius: 11px; padding: 3px 9px; font-size: 10.5px; font-weight: 700;")
            elif kind_lower == "expense":
                pill.setStyleSheet("background: #fff4df; color: #a66b13; border-radius: 11px; padding: 3px 9px; font-size: 10.5px; font-weight: 700;")
            elif kind_lower == "loan":
                pill.setStyleSheet("background: #e9efff; color: #3159c8; border-radius: 11px; padding: 3px 9px; font-size: 10.5px; font-weight: 700;")

            cell = self._tbl_recent.cellWidget(row_idx, 3)
            if cell is None:
                self._tbl_recent.setCellWidget(row_idx, 3, pill)
            else:
                # replace
                self._tbl_recent.setCellWidget(row_idx, 3, pill)

            # Amount
            amt_item = self._tbl_recent.item(row_idx, 4)
            if not amt_item:
                amt_item = self._tbl_recent.setItem(row_idx, 4, QTableWidgetItem())
            amt = item.get("amount", 0)
            from app.utils.formatters import format_money
            amt_item.setText(format_money(Decimal(str(amt))))

        # If no items, show empty state
        if not items:
            self._tbl_recent.setRowCount(1)
            empty_item = self._tbl_recent.item(0, 0)
            if not empty_item:
                empty_item = self._tbl_recent.setItem(0, 0, QTableWidgetItem())
            empty_item.setText("No records found")
            for col in range(5):
                self._tbl_recent.setSpan(0, col, 1, 1)  # just show single message

    def _on_month_change(self, month_key: str) -> None:
        """Called when user changes the month selector."""
        from app.utils.date_helpers import Period
        self._period = Period.for_month(month_key)
        self._ctx.period = self._period
        self._refresh()

    def _on_generate_recurring(self) -> None:
        """Generate recurring bills for the selected month."""
        created = self._ctx.ensure_recurring_bills(self._period.month or current_month())
        if created > 0:
            show_toast(
                self,
                f"Generated {created} recurring bill(s) for {self._period.label or self._period.month}.",
                tone="ok",
            )
        self._refresh()

    def touch_activity(self) -> None:
        """Call from MainWindow when the user interacts."""
        pass  # touch is handled by MainWindow; we just refresh on period change