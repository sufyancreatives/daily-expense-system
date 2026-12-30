"""Udhar (loans) page – track borrowed money (you owe) and lent money (others owe you).

Features:
- Toolbar: +Add loan record
- Summary strip: You owe / Owed to you / Net outstanding
- Loan records table with person, direction, original, paid/received, remaining, status
- Add loan modal (person name, direction, original amount, already paid/received)
- Repayment recording per loan
- Partial settlements tracked

Prototype mapping:
- Toolbar with Add loan button
- Summary strip: You owe / Owed to you / Net outstanding
- Table: Person, Direction, Original, Paid / received, Remaining, Status, Actions
- Repayment buttons per loan record"""
from __future__ import annotations

from typing import Any, Optional

from PyQt6.QtCore import Qt, QDate, pyqtSlot
from PyQt6.QtWidgets import (  # type: ignore[attr-defined]
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QPushButton, QComboBox, QLineEdit, QTableWidget,
    QHeaderView, QAbstractItemView, QFrame, QCheckBox,
)
from PyQt6.QtGui import QIcon

from app.services.loan_service import LoanService
from app.ui.widgets import (
    PillLabel,
    StatCard,
    build_table,
    show_toast,
    confirm_dialog,
)
from app.utils.date_helpers import current_month


class LoansPage(QWidget):
    """Udhar / loans management page."""

    def __init__(self, ctx: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._actor = ctx.auth.current_user
        self._service: LoanService = ctx.loans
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

        self._add_btn = QPushButton("+ Add udhar record")
        self._add_btn.clicked.connect(self._on_add_loan)
        toolbar.addWidget(self._add_btn)

        # Summary strip
        self._sum_owe = QLabel("You owe Rs. 0")
        self._sum_lent = QLabel("Owed to you Rs. 0")
        self._sum_net = QLabel("Net outstanding Rs. 0")
        for s in (self._sum_owe, self._sum_lent, self._sum_net):
            s.setObjectName("summarySmall")
            s.setStyleSheet(
                f"color: {__import__('app.ui.theme').themed_palette('muted')} ; font-size: 11px; font-weight: 600;"
            )
        sum_layout = QHBoxLayout()
        sum_layout.addStretch()
        sum_layout.addWidget(self._sum_owe)
        sum_layout.addWidget(self._sum_lent)
        sum_layout.addWidget(self._sum_net)
        sum_layout.addStretch()
        layout.addLayout(sum_layout)

        # --- Loans table ---
        self._tbl_loans = build_table(
            columns=["person_name", "loan_type", "original_amount", "repaid_amount", "remaining", "status", "actions"],
            headers=["Person", "Direction", "Original", "Paid / received", "Remaining", "Status", "Actions"],
            stretch_columns=[0],
        )
        layout.addWidget(QLabel("Loan records"))
        layout.addWidget(self._tbl_loans, 1)

    def _refresh(self) -> None:
        """Refresh the loans page data."""
        if not self._actor:
            return
        try:
            loans = self._service.list_loans(self._actor)
        except Exception as e:
            from app.ui.widgets import show_toast
            show_toast(self, f"Error loading loans: {e}", tone="danger")
            loans = []

        self._fill_table(loans)
        # Update summary strip using service totals
        from decimal import Decimal
        from app.utils.formatters import format_money
        try:
            totals = self._service.totals(self._actor)
        except Exception:
            totals = {"borrowed_outstanding": 0, "lent_outstanding": 0, "net_position": 0}

        borrowed = totals.get("borrowed_outstanding", 0) or 0
        lent = totals.get("lent_outstanding", 0) or 0
        net = totals.get("net_position", 0) or 0

        self._sum_owe.setText(f"You owe {format_money(Decimal(str(borrowed)))}")
        self._sum_lent.setText(f"Owed to you {format_money(Decimal(str(lent)))}")
        self._sum_net.setText(f"Net outstanding {format_money(Decimal(str(net)))}")

    def _fill_table(self, loans: list[Any]) -> None:
        """Populate the loans table."""
        from app.ui.widgets import PillLabel

        self._tbl_loans.setRowCount(len(loans))
        for row_idx, loan in enumerate(loans):
            # person_name
            pt_item = self._tbl_loans.item(row_idx, 0)
            if not pt_item:
                pt_item = self._tbl_loans.setItem(row_idx, 0, QTableWidgetItem())
            pt_item.setText(loan.person_name if hasattr(loan, 'person_name') else "")

            # loan_type pill
            lt = (loan.loan_type or "").capitalize()
            pill = QLabel(lt)
            pill.setProperty("pill", lt.lower())
            if lt == "Borrowed":
                pill.setStyleSheet("background: #eaf7f1; color: #14845d; border-radius: 11px; padding: 3px 9px; font-size: 10.5px; font-weight: 700;")
            elif lt == "Lent":
                pill.setStyleSheet("background: #e9efff; color: #3159c8; border-radius: 11px; padding: 3px 9px; font-size: 10.5px; font-weight: 700;")

            cell = self._tbl_loans.cellWidget(row_idx, 1)
            if cell is None:
                self._tbl_loans.setCellWidget(row_idx, 1, pill)
            else:
                self._tbl_loans.setCellWidget(row_idx, 1, pill)

            # original amount
            orig_item = self._tbl_loans.item(row_idx, 2)
            if not orig_item:
                orig_item = self._tbl_loans.setItem(row_idx, 2, QTableWidgetItem())
            from app.utils.formatters import format_money
            orig_item.setText(format_money(Decimal(str(getattr(loan, 'original_amount', 0)))))

            # repaid amount
            repay_item = self._tbl_loans.item(row_idx, 3)
            if not repay_item:
                repay_item = self._tbl_loans.setItem(row_idx, 3, QTableWidgetItem())
            repay_item.setText(format_money(Decimal(str(getattr(loan, 'repaid_amount', 0)))))

            # remaining
            rem_item = self._tbl_loans.item(row_idx, 4)
            if not rem_item:
                rem_item = self._tbl_loans.setItem(row_idx, 4, QTableWidgetItem())
            rem = max(Decimal("0"), Decimal(str(getattr(loan, 'original_amount', 0))) - Decimal(str(getattr(loan, 'repaid_amount', 0))))
            rem_item.setText(format_money(rem))

            # status pill
            status = (getattr(loan, 'status', 'pending') or "pending").capitalize()
            status_pill = QLabel(status)
            status_pill.setProperty("pill", status.lower())
            if status.lower() == "pending":
                status_pill.setStyleSheet("background: #fff4df; color: #a66b13; border-radius: 11px; padding: 3px 9px; font-size: 10.5px; font-weight: 700;")
            elif status.lower() == "partially_paid":
                status_pill.setStyleSheet("background: #eaf7f1; color: #14845d; border-radius: 11px; padding: 3px 9px; font-size: 10.5px; font-weight: 700;")
            elif status.lower() == "paid" or status.lower() == "settled":
                status_pill.setStyleSheet("background: #eaf7f1; color: #14845d; border-radius: 11px; padding: 3px 9px; font-size: 10.5px; font-weight: 700;")

            cell = self._tbl_loans.cellWidget(row_idx, 5)
            if cell is None:
                self._tbl_loans.setCellWidget(row_idx, 5, status_pill)
            else:
                self._tbl_loans.setCellWidget(row_idx, 5, status_pill)

            # actions (Repay / Edit / Delete)
            from PyQt6.QtWidgets import QWidget as QW
            act_btns = QW()
            act_layout = QHBoxLayout(act_btns)
            act_layout.setContentsMargins(0, 0, 0, 0)
            act_layout.setSpacing(4)
            btn_repay = QPushButton("Repay")
            btn_repay.setProperty("variant", "soft")
            btn_repay.clicked.connect(lambda _, l=loan: self._on_repay_loan(l))
            act_layout.addWidget(btn_repay)
            btn_edit = QPushButton("Edit")
            btn_edit.setProperty("variant", "soft")
            btn_edit.clicked.connect(lambda _, l=loan: self._on_edit_loan(l))
            act_layout.addWidget(btn_edit)
            btn_del = QPushButton("Del")
            btn_del.setProperty("variant", "danger")
            btn_del.clicked.connect(lambda _, l=loan: self._on_delete_loan(l))
            act_layout.addWidget(btn_del)
            act_layout.addStretch()
            self._tbl_loans.setCellWidget(row_idx, 6, act_btns)

        if not loans:
            self._tbl_loans.setRowCount(1)
            empty = self._tbl_loans.item(0, 0)
            if not empty:
                empty = self._tbl_loans.setItem(0, 0, QTableWidgetItem())
            empty.setText("No loan records found")
            for c in range(7):
                self._tbl_loans.setSpan(0, c, 1, 1)

    def _on_add_loan(self) -> None:
        from app.ui.widgets import form_field, show_toast
        show_toast(self, "Add loan - record borrowed or lent amount", tone="info")

    def _on_repay_loan(self, loan: Any) -> None:
        from app.ui.widgets import form_field, show_toast
        show_toast(self, f"Record repayment for: {loan.person_name}", tone="info")

    def _on_edit_loan(self, loan: Any) -> None:
        show_toast(self, f"Edit loan: {loan.person_name}", tone="info")

    def _on_delete_loan(self, loan: Any) -> None:
        from app.ui.widgets import confirm_dialog
        dlg = confirm_dialog(
            self,
            "Delete loan",
            f"Are you sure you want to delete loan with {loan.person_name}?",
        )
        if dlg:
            # TODO: call self._service.delete_loan(self._actor, loan.id)
            show_toast(self, "Delete simulated (not connected to service)", tone="info")

    def touch_activity(self) -> None:
        """Called from MainWindow on user interaction."""
        pass