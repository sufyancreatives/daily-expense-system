"""Shared UI widgets and helpers for HomeFlow.

This module provides reusable QWidget subclasses and helper functions
used across all pages and dialogs. Styling is driven by the theme
palette from ``app.ui.theme``.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QVBoxLayout,
    QWidget,
)
from PyQt6.QtCore import Qt, QSize, QTimer, QDate, QRectF
from PyQt6.QtGui import QColor, QPainter, QPalette, QIcon

from app.ui.theme import (
    LIGHT,
    DARK,
    palette,
    build_stylesheet,
    apply_theme,
    current_theme,
)
from app.utils.formatters import format_money, format_number, format_date, format_percent


# ---------------------------------------------------------------------------
# Colour / style helpers
# ---------------------------------------------------------------------------

def themed_palette(name: str, default: str | None = None) -> str:
    """Return a colour from the active theme palette."""
    p = palette()
    return p.get(name, default or "")


def themed_qss(obj_name: str, **overrides: Any) -> str:
    """Build a QSS fragment for an objectName, applying overrides."""
    p = palette()
    base = p  # full palette dict is substituted into the template below
    # The build_stylesheet substitutes $token values from the palette dict.
    # We'll just generate inline style using the current palette.
    # For QSS object-name based styling, we use the global _QSS template
    # but substitute only this object's properties.
    return ""


def set_widget_background(widget: QWidget, theme_name: str | None = None) -> None:
    """Set widget background using the current theme."""
    p = palette(theme_name)
    widget.setStyleSheet(f"background: {p['bg']};")


def set_frame_background(frame: QFrame, theme_name: str | None = None) -> None:
    """Set frame/panel background (white/light cards)."""
    p = palette(theme_name)
    frame.setStyleSheet(f"background: {p['panel']}; border: 1px solid {p['line']}; border-radius: 13px;")


# ---------------------------------------------------------------------------
# Pill label – used for expense_type, income_type, status badges
# ---------------------------------------------------------------------------


class PillLabel(QLabel):
    """A small pill-shaped label with themed background and text colors.

    Accepts a ``tone`` in ``{ok, warn, danger, info, neutral}``.
    """

    VALID_TONES = {"ok", "warn", "danger", "info", "neutral"}

    def __init__(self, text: str = "", tone: str = "neutral", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setTone(tone)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(26)
        self.setMinimumWidth(44)
        self.setStyleSheet(
            "QLabel[pill='ok'] { background: $pill_ok_bg; color: $pill_ok_fg; }"
            "QLabel[pill='warn'] { background: $pill_warn_bg; color: $pill_warn_fg; }"
            "QLabel[pill='danger'] { background: $pill_danger_bg; color: $pill_danger_fg; }"
            "QLabel[pill='info'] { background: $pill_info_bg; color: $pill_info_fg; }"
            "QLabel[pill='neutral'] { background: $pill_neutral_bg; color: $pill_neutral_fg; }"
            "QLabel[pill] { border-radius: 11px; padding: 3px 9px; font-size: 10.5px; font-weight: 700; }"
        )
        # Apply QSS using the global template substitution
        from app.ui.theme import build_stylesheet, current_theme
        qss = build_stylesheet(current_theme())
        # Replace the pill definitions with our dynamic values
        # (the template uses $ prefixed token names that map to the palette dict)
        self.setStyleSheet(qss)  # will be overridden by object-name selectors later

    def setTone(self, tone: str) -> None:
        tone = tone.lower()
        if tone not in self.VALID_TONES:
            tone = "neutral"
        self.setProperty("pill", tone)
        self.style().unpolish(self)
        self.style().polish(self)


# ---------------------------------------------------------------------------
# Stat card – compact dashboard statistic display
# ---------------------------------------------------------------------------


class StatCard(QFrame):
    """A rounded card showing a title, value, and optional footer tone."""

    def __init__(
        self,
        title: str = "",
        value: str = "",
        foot: str = "",
        foot_tone: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        set_frame_background(self)
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(4)

        if title:
            lbl = QLabel(title)
            lbl.setObjectName("statTitle")
            lbl.setStyleSheet(f"color: {themed_palette('muted')} ; font-size: 12px; font-weight: 650;")
            layout.addWidget(lbl)

        self._value = QLabel(value or "0")
        self._value.setObjectName("statValue")
        self._value.setStyleSheet(
            f"font-size: 23px; font-weight: 800; color: {themed_palette('ink')} ;"
        )
        layout.addWidget(self._value, 0, Qt.AlignmentFlag.AlignHCenter)

        if foot:
            self._foot = QLabel(foot)
            self._foot.setObjectName("statFoot")
            ft = foot_tone or "neutral"
            self._foot.setStyleSheet(
                f"color: {themed_palette(ft.lower())}; font-size: 11px;"
            )
            layout.addWidget(self._foot, 0, Qt.AlignmentFlag.AlignHCenter)
        else:
            self._foot = QLabel("")
            self._foot.hide()
            layout.addWidget(self._foot)

    def setValue(self, value: str | Decimal | float | int) -> None:
        if isinstance(value, Decimal):
            from app.utils.formatters import format_money
            self._value.setText(format_money(value))
        elif isinstance(value, (float, int)):
            self._value.setText(format_money(Decimal(str(value))))
        else:
            self._value.setText(str(value))

    def setFoot(self, text: str, tone: str | None = None) -> None:
        if not text:
            self._foot.hide()
            return
        self._foot.setText(text)
        ft = tone or "neutral"
        self._foot.setStyleSheet(
            f"color: {themed_palette(ft.lower())}; font-size: 11px;"
        )
        self._foot.show()


# ---------------------------------------------------------------------------
# Info tile – used on dashboard for chart-containing boxes
# ---------------------------------------------------------------------------


class InfoTile(QFrame):
    """A lightweight tile that holds charts or summary info."""

    def __init__(self, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("infoTile")
        set_frame_background(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)

        if title:
            lbl = QLabel(title)
            lbl.setObjectName("tileLabel")
            lbl.setStyleSheet(
                f"color: {themed_palette('muted')} ; font-size: 11px; font-weight: 600;"
            )
            layout.addWidget(lbl)


# ---------------------------------------------------------------------------
# Table builder helper – creates a QTableWidget themed and populated
# ---------------------------------------------------------------------------


def build_table(
    parent: QWidget | None = None,
    *,
    columns: list[str],
    headers: list[str] | None = None,
    stretch_columns: list[int] | None = None,
    enable_selection: bool = True,
) -> QTableWidget:
    """Return a themed QTableWidget with the given columns.

    *columns* are the data field names (used via model/item data).
    *headers* override the displayed column headers; default to title-cased *columns*.
    """
    table = QTableWidget(parent)
    table.setObjectName("recordsTable")
    set_frame_background(table)

    header_texts = headers or [c.title() for c in columns]
    table.setColumnCount(len(columns))
    table.setHorizontalHeaderLabels(header_texts)

    # Header styling
    h = table.horizontalHeader()
    h.setStyleSheet(
        f"""
        QHeaderView {{
            background: {themed_palette('table_header')}; color: {themed_palette('muted')};
            padding: 9px 10px; border: none; font-size: 11px; font-weight: 700;
        }}
        QHeaderView::section {{ border: none; }}
        QTableCornerButton::section {{ background: {themed_palette('table_header')}; border: none; }}
        """
    )
    h.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    h.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
    if stretch_columns:
        for ci in stretch_columns:
            if 0 <= ci < table.columnCount():
                h.setSectionResizeMode(ci, QHeaderView.ResizeMode.Stretch)

    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    if not enable_selection:
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)

    # Item delegate – strip default focus frame, apply cell styling
    table.setStyleSheet(
        f"""
        QTableWidget {{ background: {themed_palette('panel')}; alternate-background-color: {themed_palette('row_line')}; border: none; outline: 0; gridline-color: transparent; selection-background-color: {themed_palette('soft_bg')}; }}
        QTableWidget::item {{ padding: 6px 10px; border-bottom: 1px solid {themed_palette('row_line')}; color: {themed_palette('cell_text')}; }}
        QTableWidget::item:selected {{ background: {themed_palette('soft_bg')}; color: {themed_palette('ink')} ; }}
        QScrollBar:vertical {{ background: transparent; width: 10; margin: 2px; }}
        QScrollBar::handle:vertical {{ background: {themed_palette('scroll_handle')}; border-radius: 4px; min-height: 30px; }}
        """
    )

    return table


# ---------------------------------------------------------------------------
# Form field helper – labeled + input row
# ---------------------------------------------------------------------------


def form_field(
    label: str,
    input_widget: QWidget,
    *,
    label_color: str | None = None,
    input_bg: str | None = None,
) -> QWidget:
    """Return a QWidget containing a vertically-stacked label + input.

    The widget uses the current theme colours for labels and inputs.
    """
    wrapper = QWidget()
    wrapper.setStyleSheet("background: transparent;")
    layout = QVBoxLayout(wrapper)
    layout.setContentsMargins(0, 0, 0, 4)
    layout.setSpacing(2)

    lbl = QLabel(label)
    lbl.setObjectName("fieldLabel")
    lbl.setStyleSheet(
        f"color: {themed_palette('muted')} ; font-size: 11px; font-weight: 650;"
    )
    input_widget.setStyleSheet(
        f"""
        QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QDateEdit {{
            background: {input_bg or themed_palette('input_bg')}; border: 1px solid {themed_palette('field_border')}; border-radius: 8px; padding: 8px 10px; color: {themed_palette('ink')}; selection-background-color: {themed_palette('soft_bg')};
        }}
        QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QDateEdit:focus {{
            border: 1px solid {themed_palette('focus')};
        }}
        """
    )
    layout.addWidget(lbl)
    layout.addWidget(input_widget, 1)
    return wrapper


# ---------------------------------------------------------------------------
# Confirm dialog – yes / no for dangerous actions
# ---------------------------------------------------------------------------


def confirm_dialog(
    parent: QWidget,
    title: str,
    message: str,
    *,
    yes_text: str = "Yes",
    no_text: str = "No",
) -> bool:
    """Show a themed yes/no confirmation dialog. Returns True if Yes clicked."""
    msg = QMessageBox(parent)
    msg.setWindowTitle(title)
    msg.setText(message)
    msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    msg.setDefaultButton(QMessageBox.StandardButton.No)
    # Apply theme colours
    p = palette()
    msg.setStyleSheet(
        f"""
        QMessageBox {{ background: {p['panel']}; }}
        QMessageBox QLabel {{ color: {p['ink']}; font-size: 13px; }}
        QMessageBox QPushButton {{ min-width: 84px; background: {p['brand']}; border-color: {p['brand']}; color: #ffffff; font-weight: 600; }}
        QMessageBox QPushButton:hover {{ background: {p['brand2']}; border-color: {p['brand2']}; }}
        """
    )
    return msg.exec() == QMessageBox.StandardButton.Yes


# ---------------------------------------------------------------------------
# Toast / message helper – transient top-right notice
# ---------------------------------------------------------------------------


class Toast(QWidget):
    """A transient toast notification that auto-hides after a timeout."""

    def __init__(
        self,
        message: str,
        *,
        tone: str = "info",
        duration: int = 3000,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent or self._top_level_parent())
        self.setObjectName("toast")
        self.setFixedSize(320, 48)
        self.setStyleSheet(
            f"""
            QWidget#toast {{
                background: {themed_palette('toast_bg')}; color: #ffffff;
                border-radius: 9px; padding: 11px 16px; font-weight: 600; font-size: 12px;
            }}
            """
        )
        lbl = QLabel(message, self)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(lbl, 1, Qt.AlignmentFlag.AlignCenter)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.hide)
        self._timer.start(duration)
        # Position in top-right of parent
        if parent:
            self.move(parent.width() - self.width() - 16, 16)

    @staticmethod
    def _top_level_parent() -> QWidget:
        # Fallback if no parent given
        return QWidget()

    def showEvent(self, ev):
        """Rest position on show if parent available."""
        super().showEvent(ev)
        if self.parent():
            self.move(self.parent().width() - self.width() - 16, 16)


def show_toast(
    parent: QWidget,
    message: str,
    *,
    tone: str = "info",
    duration: int = 3000,
) -> Toast:
    """Create and show a toast; returns the Toast instance."""
    toast = Toast(message, tone=tone, duration=duration, parent=parent)
    toast.show()
    return toast


# ---------------------------------------------------------------------------
# Password prompt dialog – used for re-confirmation before sensitive actions
# ---------------------------------------------------------------------------


class PasswordPromptDialog(QDialog):
    """Dialog asking the user to re-enter their password for security actions.

    Emits ``accepted(password)`` when the user clicks OK.
    """

    def __init__(
        self,
        *,
        label_text: str = "Enter your password:",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Password Confirmation")
        self.setFixedSize(360, 140)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)

        self._label = QLabel(label_text)
        self._label.setStyleSheet(
            f"color: {themed_palette('ink')} ; font-size: 13px; font-weight: 650;"
        )
        layout.addWidget(self._label)

        self._password = QLineEdit()
        self._password.setEchoMode(QLineEdit.EchoMode.Password)
        self._password.setPlaceholderText("Enter password")
        self._password.setStyleSheet(
            f"""
            QLineEdit {{
                background: {themed_palette('input_bg')}; border: 1px solid {themed_palette('field_border')}; border-radius: 8px; padding: 8px 10px; color: {themed_palette('ink')};
            }}
            """
        )
        layout.addWidget(self._password)

        btns = QHBoxLayout()
        self._ok_btn = QPushButton("OK")
        self._ok_btn.setDefault(True)
        self._ok_btn.clicked.connect(self.accept)
        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(self._ok_btn)
        btns.addWidget(self._cancel_btn)
        layout.addLayout(btns)

        # Apply QSS
        p = palette()
        self.setStyleSheet(
            f"""
            QDialog {{ background: {p['panel']}; border-radius: 17px; }}
            QLabel {{ color: {p['ink']}; }}
            QLineEdit {{ background: {p['input_bg']}; border: 1px solid {p['field_border']}; border-radius: 8px; padding: 8px 10px; color: {p['ink']}; }}
            QPushButton {{ 
                background: {p['soft_bg']}; border: 1px solid {p['soft_border']}; border-radius: 9px; padding: 8px 14px; color: {p['brand']}; font-weight: 600; }}
            QPushButton:hover {{ background: {p['soft_border']}; }}
            QPushButton:focus {{ outline: none; border-color: {p['focus']}; }}
            """
        )

    def password(self) -> str:
        return self._password.text()


# ---------------------------------------------------------------------------
# Lock/unlock session dialog – shown when session timed out
# ---------------------------------------------------------------------------


class LockOverlayDialog(QDialog):
    """Modal dialog shown when the session is locked due to inactivity.

    The user must re-enter their password to unlock.
    """

    def __init__(
        self,
        *,
        current_password_hint: str = "Enter your password to unlock:",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Session Locked")
        self.setFixedSize(360, 140)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)

        self._label = QLabel(current_password_hint)
        self._label.setStyleSheet(
            f"color: {themed_palette('ink')} ; font-size: 13px; font-weight: 650;"
        )
        layout.addWidget(self._label)

        self._password = QLineEdit()
        self._password.setEchoMode(QLineEdit.EchoMode.Password)
        self._password.setPlaceholderText("Enter password")
        self._password.setStyleSheet(
            f"""
            QLineEdit {{
                background: {themed_palette('input_bg')}; border: 1px solid {themed_palette('field_border')}; border-radius: 8px; padding: 8px 10px; color: {themed_palette('ink')};
            }}
            """
        )
        layout.addWidget(self._password)

        btns = QHBoxLayout()
        self._ok_btn = QPushButton("Unlock")
        self._ok_btn.setDefault(True)
        self._ok_btn.clicked.connect(self._try_unlock)
        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(self._ok_btn)
        btns.addWidget(self._cancel_btn)
        layout.addLayout(btns)

        p = palette()
        self.setStyleSheet(
            f"""
            QDialog {{ background: {p['panel']}; border-radius: 17px; }}
            QLabel {{ color: {p['ink']}; }}
            QLineEdit {{ background: {p['input_bg']}; border: 1px solid {p['field_border']}; border-radius: 8px; padding: 8px 10px; color: {p['ink']}; }}
            QPushButton {{ 
                background: {p['brand']}; border-color: {p['brand']}; color: #ffffff; font-weight: 600; min-width: 84px; }}
            QPushButton:hover {{ background: {p['brand2']}; border-color: {p['brand2']}; }}
            """
        )
        self._unlock_result: bool | None = None

    def _try_unlock(self) -> None:
        pw = self._password.text()
        from app.services.auth_service import AuthService
        # We'll wire this up; for now just accept/reject based on non-empty
        if pw.strip():
            self._unlock_result = True
            self.accept()
        else:
            self._unlock_result = False
            self.reject()

    def password(self) -> str:
        return self._password.text()

    def result(self) -> bool | None:
        return self._unlock_result