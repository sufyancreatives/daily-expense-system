"""Light / dark colour palettes and the global Qt stylesheet.

The visual language follows the HomeFlow HTML prototype: deep navy sidebar,
soft blue-grey workspace, white rounded cards, blue primary actions and small
rounded status pills.
"""
from __future__ import annotations

from string import Template

LIGHT: dict[str, str] = {
    "bg": "#f5f7fb",
    "panel": "#ffffff",
    "ink": "#172033",
    "muted": "#778198",
    "line": "#e8ecf3",
    "brand": "#3867e8",
    "brand2": "#244fc5",
    "green": "#15966a",
    "red": "#df5b62",
    "amber": "#d58a22",
    "nav": "#111c35",
    "nav_text": "#aeb9d0",
    "nav_label": "#8290ad",
    "nav_active": "#23345a",
    "nav_border": "#2b3855",
    "side_user": "#ffffff",
    "side_role": "#9aa8c2",
    "input_bg": "#ffffff",
    "field_border": "#dfe5ef",
    "focus": "#88a5f7",
    "soft_bg": "#eef3ff",
    "soft_border": "#e0e8ff",
    "hover_bg": "#f1f4fa",
    "table_header": "#fbfcfe",
    "row_line": "#eff1f5",
    "cell_text": "#344057",
    "mini_bg": "#f1f4fa",
    "mini_text": "#526078",
    "mini_hover": "#e3e9f5",
    "scroll_handle": "#cfd6e3",
    "pill_ok_bg": "#eaf7f1",
    "pill_ok_fg": "#14845d",
    "pill_warn_bg": "#fff4df",
    "pill_warn_fg": "#a66b13",
    "pill_danger_bg": "#fff0f0",
    "pill_danger_fg": "#c34d55",
    "pill_info_bg": "#e9efff",
    "pill_info_fg": "#3159c8",
    "pill_neutral_bg": "#eef1f6",
    "pill_neutral_fg": "#5b677d",
    "notice_bg": "#eef4ff",
    "notice_border": "#dce7ff",
    "notice_fg": "#3556a2",
    "danger_fg": "#c34d55",
    "disabled_bg": "#f1f4f9",
    "disabled_fg": "#9aa4b8",
    "toast_bg": "#152342",
    "white": "#ffffff",
    "chart_income": "#9eb5fa",
    "chart_expense": "#426be5",
    "chart_accent": "#15966a",
    "chart_amber": "#e4a23c",
    "login_grad_a": "#101c38",
    "login_grad_b": "#1e3972",
    "shadow": "#dfe5ef",
}

DARK: dict[str, str] = {
    "bg": "#0e1628",
    "panel": "#16223a",
    "ink": "#e8eefb",
    "muted": "#93a1bb",
    "line": "#253351",
    "brand": "#5b86f5",
    "brand2": "#7aa0ff",
    "green": "#3fcf9a",
    "red": "#ff7a84",
    "amber": "#f0b055",
    "nav": "#0a1120",
    "nav_text": "#9fb0cf",
    "nav_label": "#6f81a3",
    "nav_active": "#1d2c4c",
    "nav_border": "#22304d",
    "side_user": "#ffffff",
    "side_role": "#8fa2c4",
    "input_bg": "#101b30",
    "field_border": "#2c3c5c",
    "focus": "#5b86f5",
    "soft_bg": "#1d2e52",
    "soft_border": "#2c4270",
    "hover_bg": "#1d2b47",
    "table_header": "#131e33",
    "row_line": "#222f4b",
    "cell_text": "#cdd8ee",
    "mini_bg": "#223252",
    "mini_text": "#b9c7e2",
    "mini_hover": "#2c3f66",
    "scroll_handle": "#33456a",
    "pill_ok_bg": "#123a30",
    "pill_ok_fg": "#5fe0b0",
    "pill_warn_bg": "#3d2f14",
    "pill_warn_fg": "#f3bd66",
    "pill_danger_bg": "#3f1f26",
    "pill_danger_fg": "#ff8f97",
    "pill_info_bg": "#1c2f5c",
    "pill_info_fg": "#9bbcff",
    "pill_neutral_bg": "#22304c",
    "pill_neutral_fg": "#a9b7d1",
    "notice_bg": "#182b4f",
    "notice_border": "#2a4270",
    "notice_fg": "#b3caff",
    "danger_fg": "#ff8f97",
    "disabled_bg": "#1a2740",
    "disabled_fg": "#6c7d9c",
    "toast_bg": "#2a3d66",
    "white": "#ffffff",
    "chart_income": "#5f7fd8",
    "chart_expense": "#8fb0ff",
    "chart_accent": "#3fcf9a",
    "chart_amber": "#f0b055",
    "login_grad_a": "#080f1e",
    "login_grad_b": "#16294f",
    "shadow": "#1c2a46",
}

THEMES = {"light": LIGHT, "dark": DARK}
_current_theme = "light"


def palette(theme_name: str | None = None) -> dict[str, str]:
    name = theme_name or _current_theme
    return THEMES.get(name, LIGHT)


def current_theme() -> str:
    return _current_theme


_QSS = Template(
    """
* { font-family: "Segoe UI", "Inter", "Arial"; font-size: 13px; color: $ink; }
QWidget { color: $ink; }
QMainWindow, QDialog, QWidget#appRoot, QWidget#mainArea, QWidget#pageContent,
QScrollArea#pageScroll, QScrollArea#pageScroll > QWidget > QWidget {
    background: $bg;
}
QScrollArea#pageScroll { border: none; }
QToolTip { background: $toast_bg; color: #ffffff; border: none; padding: 6px 8px; }

/* ---------------------------------------------------------------- sidebar */
QFrame#sidebar { background: $nav; border: none; }
QLabel#logoMark {
    background: #426ef0; color: #ffffff; border-radius: 11px;
    font-size: 19px; font-weight: 800; min-width: 35px; max-width: 35px;
    min-height: 35px; max-height: 35px;
}
QLabel#logoText { color: #ffffff; font-size: 19px; font-weight: 800; }
QLabel#navLabel { color: $nav_label; font-size: 10px; font-weight: 700; letter-spacing: 1px; padding: 12px 12px 4px 12px; }
QPushButton[nav="true"] {
    background: transparent; color: $nav_text; border: none; text-align: left;
    padding: 10px 12px; border-radius: 9px; font-size: 13px; font-weight: 600;
}
QPushButton[nav="true"]:hover { background: $nav_active; color: #ffffff; }
QPushButton[nav="true"]:checked { background: $nav_active; color: #ffffff; }
QFrame#sideDivider { background: $nav_border; max-height: 1px; min-height: 1px; border: none; }
QLabel#avatar {
    background: #dce7ff; color: #3159c8; border-radius: 17px; font-weight: 800;
    min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px; font-size: 14px;
}
QLabel#sideUser { color: $side_user; font-weight: 700; }
QLabel#sideRole { color: $side_role; font-size: 11px; }
QPushButton[side="true"] {
    background: transparent; color: $nav_text; border: 1px solid $nav_border;
    border-radius: 8px; padding: 6px 8px; font-size: 11px; font-weight: 600;
}
QPushButton[side="true"]:hover { background: $nav_active; color: #ffffff; }

/* ---------------------------------------------------------------- top bar */
QLabel#eyebrow { color: $muted; font-size: 11px; font-weight: 700; letter-spacing: 0.6px; }
QLabel#pageTitle { font-size: 25px; font-weight: 800; }
QLabel#pageIntro { color: $muted; font-size: 12px; }
QLabel#sectionTitle { font-size: 17px; font-weight: 750; }
QLabel#muted { color: $muted; }
QLabel#smallMuted { color: $muted; font-size: 11px; }
QLabel#fieldLabel { color: $muted; font-size: 11px; font-weight: 650; }
QLabel#dialogTitle { font-size: 18px; font-weight: 800; }
QLabel#errorLabel {
    color: $danger_fg; background: $pill_danger_bg; border-radius: 8px;
    padding: 8px 10px; font-size: 12px; font-weight: 600;
}
QLabel#notice {
    background: $notice_bg; border: 1px solid $notice_border; color: $notice_fg;
    border-radius: 10px; padding: 11px 13px; font-size: 12px;
}
QLabel[reminder="true"] {
    background: $pill_warn_bg; color: $pill_warn_fg; border-radius: 9px;
    padding: 8px 12px; font-size: 12px; font-weight: 600;
}
QLabel#emptyLabel { color: $muted; padding: 30px; font-size: 12px; }
QLabel#toast {
    background: $toast_bg; color: #ffffff; padding: 11px 16px; border-radius: 9px;
    font-weight: 600; font-size: 12px;
}
QLabel#toast, QLabel#toast * { color: #ffffff; }

/* ------------------------------------------------------------------ cards */
QFrame#card { background: $panel; border: 1px solid $line; border-radius: 13px; }
QFrame#infoTile { background: $bg; border: 1px solid $line; border-radius: 10px; }
QLabel#tileLabel { color: $muted; font-size: 11px; font-weight: 600; }
QLabel#tileValue { font-size: 17px; font-weight: 800; }
QLabel#statTitle { color: $muted; font-size: 12px; font-weight: 650; }
QLabel#statIcon {
    background: $soft_bg; color: $brand; border-radius: 10px; font-size: 16px; font-weight: 700;
    min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px;
}
QLabel#statValue { font-size: 23px; font-weight: 800; }
QLabel#statFoot { color: $muted; font-size: 11px; }
QLabel#statFoot[tone="green"] { color: $green; }
QLabel#statFoot[tone="red"] { color: $red; }
QLabel#statFoot[tone="amber"] { color: $amber; }
QLabel#summarySmall { color: $muted; font-size: 11px; font-weight: 600; }
QLabel#summaryValue { font-size: 19px; font-weight: 800; }
QLabel#chartLegend { color: $muted; font-size: 11px; }
QLabel#detailsText { color: $cell_text; font-size: 12px; }

/* ------------------------------------------------------------------ pills */
QLabel[pill="ok"] { background: $pill_ok_bg; color: $pill_ok_fg; }
QLabel[pill="warn"] { background: $pill_warn_bg; color: $pill_warn_fg; }
QLabel[pill="danger"] { background: $pill_danger_bg; color: $pill_danger_fg; }
QLabel[pill="info"] { background: $pill_info_bg; color: $pill_info_fg; }
QLabel[pill="neutral"] { background: $pill_neutral_bg; color: $pill_neutral_fg; }
QLabel[pill] { border-radius: 11px; padding: 3px 9px; font-size: 10.5px; font-weight: 700; }

/* ---------------------------------------------------------------- buttons */
QPushButton {
    background: $panel; border: 1px solid $field_border; border-radius: 9px;
    padding: 8px 14px; color: $ink; font-weight: 600;
}
QPushButton:hover { background: $hover_bg; }
QPushButton:pressed { background: $soft_bg; }
QPushButton:disabled { background: $disabled_bg; color: $disabled_fg; border-color: $line; }
QPushButton:focus { outline: none; border-color: $focus; }
QPushButton[variant="primary"] { background: $brand; border-color: $brand; color: #ffffff; font-weight: 700; }
QPushButton[variant="primary"]:hover { background: $brand2; border-color: $brand2; }
QPushButton[variant="primary"]:pressed { background: $brand2; }
QPushButton[variant="soft"] { background: $soft_bg; color: $brand; border-color: $soft_border; }
QPushButton[variant="soft"]:hover { background: $soft_border; }
QPushButton[variant="danger"] { color: $danger_fg; }
QPushButton[variant="danger"]:hover { background: $pill_danger_bg; }
QPushButton[variant="mini"] {
    background: $mini_bg; color: $mini_text; border: none; border-radius: 6px;
    padding: 5px 9px; font-size: 11px; font-weight: 600;
}
QPushButton[variant="mini"]:hover { background: $mini_hover; color: $ink; }
QPushButton[variant="link"] { background: transparent; border: none; color: $brand; padding: 4px; font-weight: 600; }
QPushButton[variant="link"]:hover { color: $brand2; background: transparent; }

/* ----------------------------------------------------------------- inputs */
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QDateEdit, QSpinBox, QDoubleSpinBox {
    background: $input_bg; border: 1px solid $field_border; border-radius: 8px;
    padding: 8px 10px; color: $ink; selection-background-color: $soft_bg; selection-color: $ink;
}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QDateEdit:focus,
QSpinBox:focus, QDoubleSpinBox:focus { border: 1px solid $focus; }
QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled, QSpinBox:disabled {
    background: $disabled_bg; color: $disabled_fg;
}
QLineEdit[invalid="true"] { border: 1px solid $red; }
QComboBox::drop-down, QDateEdit::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView {
    background: $panel; border: 1px solid $line; outline: 0; padding: 4px;
    selection-background-color: $soft_bg; selection-color: $brand;
}
QCheckBox { spacing: 8px; color: $ink; font-size: 12.5px; }
QCheckBox::indicator { width: 16px; height: 16px; }
QDateEdit QCalendarWidget QWidget { color: $ink; }

/* ----------------------------------------------------------------- tables */
QTableWidget {
    background: $panel; alternate-background-color: $panel; border: none; outline: 0;
    gridline-color: transparent; selection-background-color: $soft_bg;
}
QTableWidget::item { padding: 6px 10px; border-bottom: 1px solid $row_line; color: $cell_text; }
QTableWidget::item:selected { background: $soft_bg; color: $ink; }
QHeaderView { background: transparent; }
QHeaderView::section {
    background: $table_header; color: $muted; padding: 9px 10px; border: none;
    border-bottom: 1px solid $line; font-size: 11px; font-weight: 700;
}
QTableCornerButton::section { background: $table_header; border: none; }
QWidget#cellBox, QWidget#cellActions { background: transparent; }

/* -------------------------------------------------------------- scrollbars */
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $scroll_handle; border-radius: 4px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: $scroll_handle; border-radius: 4px; min-width: 30px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }

/* -------------------------------------------------------- message boxes */
QMessageBox { background: $panel; }
QMessageBox QLabel { color: $ink; font-size: 13px; }
QMessageBox QPushButton { min-width: 84px; }

/* ------------------------------------------------------------- login/lock */
QWidget#loginRoot {
    background: qlineargradient(x1: 0, y1: 0, x2: 1, y2: 1, stop: 0 $login_grad_a, stop: 1 $login_grad_b);
}
QFrame#loginCard { background: $panel; border: none; border-radius: 17px; }
QLabel#loginTitle { font-size: 23px; font-weight: 800; }
QLabel#loginSubtitle { color: $muted; font-size: 12.5px; }
QLabel#loginLogo { font-size: 20px; font-weight: 800; color: $ink; }
QLabel#loginMark {
    background: #426ef0; color: #ffffff; border-radius: 11px; font-size: 19px; font-weight: 800;
    min-width: 35px; max-width: 35px; min-height: 35px; max-height: 35px;
}
QLabel#loginHint { color: $muted; font-size: 11px; }
QFrame#poweredBar { background: $panel; border: none; border-radius: 10px; }

/* ------------------------------------------------------------- report view */
QTextBrowser#reportPreview { background: $panel; border: 1px solid $line; border-radius: 13px; padding: 10px; }
QTextBrowser#reportPreview, QTextBrowser#reportPreview * { color: $ink; }
QScrollArea#plainScroll { background: $panel; border: none; }
QScrollArea#plainScroll > QWidget > QWidget { background: $panel; }
"""
)


def build_stylesheet(theme_name: str | None = None) -> str:
    return _QSS.substitute(palette(theme_name))


def apply_theme(app, theme_name: str) -> None:
    """Apply a named theme to the QApplication and remember it for widgets."""
    global _current_theme
    _current_theme = theme_name if theme_name in THEMES else "light"
    app.setStyleSheet(build_stylesheet(_current_theme))
