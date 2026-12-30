"""Main application window – sidebar navigation, period selector, page stack,
user/Logout, session inactivity timers, and auto recurring bill generation.

This is the primary UI container shown after successful login. It owns:
- The vertical navy sidebar with permission-filtered navigation buttons
- The top bar with month/year selector and user/logout buttons
- A stacked widget containing all page widgets
- Inactivity QTimer that locks the session after timeout
- ensure_recurring_bills when a month page is opened"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Optional

from PyQt6.QtCore import (Qt, QTimer, QDate, QSize, pyqtSignal, pyqtSlot)
from PyQt6.QtWidgets import (  # type: ignore[attr-defined]
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QScrollArea,
    QSpacerItem,
    QStyle,
    QVBoxLayout,
    QWidget,
    QSizePolicy,
)

from app.database import build_paths
from app.context import build_context
from app.services.auth_service import AuthService
from app.ui.theme import (
    LIGHT,
    DARK,
    palette,
    build_stylesheet,
    apply_theme,
    current_theme,
)
from app.ui.widgets import (
    PillLabel,
    StatCard,
    InfoTile,
    build_table,
    form_field,
    confirm_dialog,
    show_toast,
    PasswordPromptDialog,
    LockOverlayDialog,
)


# ---------------------------------------------------------------------------
# Top bar – month selector, user info, logout
# ---------------------------------------------------------------------------

class TopBar(QWidget):
    """Horizontal bar at the very top: eyebrow, page title, month selector,
    user avatar / name, and logout."""

    month_changed = pyqtSignal(str)  # new month key YYYY-MM
    logout_requested = pyqtSignal()
    user_menu_requested = pyqtSignal()  # show account menu

    def __init__(self, period: "Period", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._period = period
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 8, 20, 8)
        layout.setSpacing(16)

        # Eyebrow
        self._eyebrow = QLabel()
        self._eyebrow.setObjectName("eyebrow")
        self._update_eyebrow()
        layout.addWidget(self._eyebrow)

        # Page title
        self._page_title = QLabel("Dashboard")
        self._page_title.setObjectName("pageTitle")
        self._page_title.setStyleSheet(
            f"font-size: 25px; font-weight: 800; color: {palette()['ink']};"
        )
        layout.addWidget(self._page_title, 1)

        # Month selector
        from PyQt6.QtWidgets import QComboBox
        self._month_cmb = QComboBox()
        self._month_cmb.setFixedWidth(180)
        self._month_cmb.setStyleSheet(
            f"""
            QComboBox {{
                background: {palette()['input_bg']}; border: 1px solid {palette()['field_border']}; border-radius: 8px; padding: 6px 10px; color: {palette()['ink']}; min-width: 120px;
            }}
            QComboBox QAbstractItemView {{
                background: {palette()['panel']}; border: 1px solid {palette()['line']}; outline: 0; padding: 4px; selection-background-color: {palette()['soft_bg']};
            }}
            """
        )
        self._populate_month_choices()
        self._month_cmb.currentTextChanged.connect(self._on_month_changed)
        layout.addWidget(self._month_cmb)

        # User / logout section
        self._user_label = QLabel("Admin")
        self._user_label.setObjectName("sideUser")
        self._user_label.setStyleSheet(
            f"color: {palette()['side_user']}; font-weight: 700; font-size: 12px;"
        )
        layout.addWidget(self._user_label)

        self._logout_btn = QPushButton("Logout")
        self._logout_btn.setObjectName("side")
        self._logout_btn.setStyleSheet(
            f"""
            QPushButton[side='true'] {{
                background: transparent; color: {palette()['nav_text']}; border: 1px solid {palette()['nav_border']};
                border-radius: 8px; padding: 6px 8px; font-size: 11px; font-weight: 600;
            }}
            QPushButton[side='true']:hover {{ background: {palette()['nav_active']}; color: #ffffff; }}
            """
        )
        self._logout_btn.clicked.connect(self._on_logout)
        layout.addWidget(self._logout_btn)

    def _populate_month_choices(self) -> None:
        """Fill the month combo with reasonable choices (last 12 months + future)."""
        from app.utils.date_helpers import month_choices
        choices = month_choices()  # returns YYYY-MM strings
        self._month_cmb.addItems(choices)
        # Select current month
        now = current_month()
        idx = self._month_cmb.findText(now)
        if idx >= 0:
            self._month_cmb.setCurrentIndex(idx)

    def _on_month_changed(self, month_key: str) -> None:
        self._period = Period.for_month(month_key)  # type: ignore[assignment]
        self._update_eyebrow()
        self.month_changed.emit(month_key)

    def _update_eyebrow(self) -> None:
        lbl_text = f"HOUSEHOLD FINANCE / {self._period.label}"
        self._eyebrow.setText(lbl_text)

    def _on_logout(self) -> None:
        self.logout_requested.emit()


# ---------------------------------------------------------------------------
# Sidebar navigation
# ---------------------------------------------------------------------------

class Sidebar(QFrame):
    """Fixed navy sidebar with permission-filtered navigation buttons.

    Each button has ``data-page`` attribute matching the page key in the
    page stack. Buttons whose permission is missing are hidden or disabled.
    """

    page_selected = pyqtSignal(str)  # data-page value

    NAV_ITEMS = [
        ("dashboard", "Dashboard", "▦"),
        ("income", "Income", "↗"),
        ("expenses", "Expenses", "↘"),
        ("udhar", "Udhar & Loans", "⇄"),
        ("reports", "Reports", "▤"),
        ("history", "Monthly History", "◷"),
        ("categories", "Categories", "☷"),
        ("settings", "Settings", "⚙"),
    ]

    def __init__(self, actor: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sidebar")
        # Apply navy background via stylesheet; the template uses $nav
        p = palette()
        self.setStyleSheet(
            f"""
            QFrame#sidebar {{ background: {p['nav']}; border: none; }}
            QLabel#logoMark {{
                background: #426ef0; color: #ffffff; border-radius: 11px;
                font-size: 19px; font-weight: 800; min-width: 35px; max-width: 35px;
                min-height: 35px; max-height: 35px;
            }}
            QLabel#logoText { color: #ffffff; font-size: 19px; font-weight: 800; }
            QLabel#navLabel { color: {themed_palette('nav_label')} ; font-size: 10px; font-weight: 700; letter-spacing: 1px; padding: 12px 12px 4px 12px; }
            QPushButton[nav='true'] {{
                background: transparent; color: {themed_palette('nav_text')} ; border: none; text-align: left;
                padding: 10px 12px; border-radius: 9px; font-size: 13px; font-weight: 600;
            }}
            QPushButton[nav='true']:hover {{ background: {themed_palette('nav_active')} ; color: #ffffff; }}
            QPushButton[nav='true']:checked {{ background: {themed_palette('nav_active')} ; color: #ffffff; }}
            QFrame#sideDivider {{ background: {themed_palette('nav_border')} ; max-height: 1px; min-height: 1px; border: none; }}
            QLabel#avatar {{
                background: {themed_palette('side_user')} ; color: {themed_palette('side_role')} ;
                border-radius: 17px; font-weight: 800;
                min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px; font-size: 14px;
            }}
            QLabel#sideUser {{ color: {themed_palette('side_user')} ; font-weight: 700; }}
            QLabel#sideRole {{ color: {themed_palette('side_role')} ; font-size: 11px; }}
            QPushButton[side='true'] {{
                background: transparent; color: {themed_palette('nav_text')} ; border: 1px solid {themed_palette('nav_border')};
                border-radius: 8px; padding: 6px 8px; font-size: 11px; font-weight: 600;
            }}
            QPushButton[side='true']:hover {{ background: {themed_palette('nav_active')} ; color: #ffffff; }}
            """
        )

        self._actor = actor
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 24, 16, 16)
        layout.setSpacing(8)

        # Logo
        logo = QWidget()
        logo_layout = QVBoxLayout(logo)
        logo_layout.setContentsMargins(0, 0, 0, 0)
        logo_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._logo_mark = QLabel("H")
        self._logo_mark.setObjectName("loginMark")
        self._logo_mark.setStyleSheet(
            "background: #426ef0; color: #ffffff; border-radius: 11px;"
            "font-size: 19px; font-weight: 800; min-width: 35px; max-width: 35px;"
            "min-height: 35px; max-height: 35px; "
        )
        self._logo_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_layout.addWidget(self._logo_mark)

        self._logo_text = QLabel("HomeFlow")
        self._logo_text.setObjectName("logoText")
        self._logo_text.setStyleSheet("color: #ffffff; font-size: 19px; font-weight: 800;")
        logo_layout.addWidget(self._logo_text)

        layout.addWidget logo  # type: ignore[arg_type]  # noqa

        # Workspace label
        self._nav_label = QLabel("WORKSPACE")
        self._nav_label.setObjectName("navLabel")
        self._nav_label.setStyleSheet(
            f"color: {themed_palette('nav_label')} ; font-size: 10px; font-weight: 700; letter-spacing: 1px;"
        )
        layout.addWidget(self._nav_label)

        # Navigation buttons
        self._nav_buttons: dict[str, QPushButton] = {}
        for key, label, _ico in self.NAV_ITEMS:
            btn = QPushButton(label)
            btn.setObjectName("navBtn")
            btn.setProperty("nav", "true")
            btn.setStyleSheet(
                f"""
                QPushButton[nav='true'] {{
                    background: transparent; color: {themed_palette('nav_text')} ; border: none; text-align: left;
                    padding: 10px 12px; border-radius: 9px; font-size: 13px; font-weight: 600;
                }}
                QPushButton[nav='true']:hover {{ background: {themed_palette('nav_active')} ; color: #ffffff; }}
                """
            )
            # Permission check
            visible = self._is_visible(key)
            btn.setVisible(visible)
            if visible:
                btn.clicked.connect(lambda _, k=key: self.page_selected.emit(k))
            layout.addWidget(btn)
            self._nav_buttons[key] = btn

        # Side divider
        divider = QFrame()
        divider.setObjectName("sideDivider")
        divider.setStyleSheet("background: {themed_palette('nav_border')} ; max-height: 1px; min-height: 1px; border: none;")
        divider.setFixedHeight(1)
        layout.addWidget(divider, 0, Qt.AlignmentFlag.AlignBottom)

        # User area at bottom
        user_frame = QFrame()
        user_frame.setStyleSheet("background: transparent;")
        user_layout = QVBoxLayout(user_frame)
        user_layout.setContentsMargins(0, 8, 0, 0)
        user_layout.setAlignment(Qt.AlignmentFlag.AlignBottom)

        self._avatar = QLabel("A")
        self._avatar.setObjectName("avatar")
        self._avatar.setStyleSheet(
            f"background: {themed_palette('side_user')} ; color: {themed_palette('side_role')} ;"
            "border-radius: 17px; font-weight: 800; min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px; font-size: 14px;"
        )
        self._avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        user_layout.addWidget(self._avatar)

        self._user_name = QLabel(self._actor.username if self._actor else "User")
        self._user_name.setStyleSheet(f"color: {themed_palette('side_user')} ; font-weight: 700;")
        user_layout.addWidget(self._user_name)

        self._user_role = QLabel(f"Role: {self._actor.role_name if self._actor else '—'}")
        self._user_role.setStyleSheet(f"color: {themed_palette('side_role')} ; font-size: 11px;")
        user_layout.addWidget(self._user_role)

        layout.addWidget(user_frame, 0, Qt.AlignmentFlag.AlignBottom)

    def _is_visible(self, key: str) -> bool:
        """Return True if the actor can see this nav page."""
        if self._actor is None:
            return False
        # Map nav keys to permission keys
        # Admin gets everything; others filtered by PermissionService
        perm_map = {
            "dashboard": "dashboard.view",
            "income": "income.view",
            "expenses": "expenses.view",
            "udhar": "loans.view",
            "reports": "reports.view",
            "history": "dashboard.view",
            "categories": "categories.manage",  # read-level
            "settings": "settings.manage",
        }
        perm = perm_map.get(key)
        if perm is None:
            return True  # unknown = show for now
        from app.services.permission_service import PermissionService
        return PermissionService.has(self._actor, perm)

    def set_actor(self, actor: Any) -> None:
        """Update the sidebar with a new actor (e.g. after role change)."""
        self._actor = actor
        self._refresh_visibility()

    def _refresh_visibility(self) -> None:
        for key, btn in self._nav_buttons.items():
            visible = self._is_visible(key)
            btn.setVisible(visible)


# ---------------------------------------------------------------------------
# Main window – the QMainWindow container
# ---------------------------------------------------------------------------

class MainWindow(QMainWindow):
    """Top-level window shown after login.

    Responsibilities:
    - Horizontal top bar (period selector, user/logout)
    - Fixed navy sidebar (permission-filtered)
    - Central stacked widget with all page widgets
    - Session inactivity timer (lock after timeout)
    - Auto recurring bill generation on month open
    - Backup reminder toast
    """

    def __init__(self, context: "AppContext", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = context
        self._actor = context.auth.current_user
        self._period = context.period

        self.setWindowTitle("HomeFlow - Home Expense Manager")
        self.resize(1400, 900)

        # -- Stylesheet -------------------------------------------------------
        apply_theme(self.app, current_theme())  # type: ignore[attr-defined]
        # The theme is applied per-widget later; we set a global stylesheet here:
        self.setStyleSheet(build_stylesheet(current_theme()))

        # -- Central widget & stacked pages ----------------------------------
        self._central = QWidget()
        self.setCentralWidget(self._central)
        self._stack = QWidget()
        self._stack_layout = QVBoxLayout(self._stack)
        self._stack_layout.setContentsMargins(0, 0, 0, 0)
        self._stack_layout.setSpacing(0)
        self._stack.setVisible(True)

        # -- Top bar ---------------------------------------------------------
        self._top_bar = TopBar(self._period, self)
        self._top_bar.month_changed.connect(self._on_month_changed)
        self._top_bar.logout_requested.connect(self._on_logout)
        self._top_bar.user_menu_requested.connect(self._show_user_menu)

        # -- Sidebar ---------------------------------------------------------
        self._sidebar = Sidebar(self._actor, self)
        self._sidebar.page_selected.connect(self._nav_to_page)

        # -- Period timer (inactivity lock) ---------------------------------
        self._inactivity_timer = QTimer(self)
        self._inactivity_timer.timeout.connect(self._on_inactivity_timeout)
        self._inactivity_timer.setInterval(60_000)  # 1 minute for testing; real = 10 min * 60_000
        # Touch on any meaningful widget interaction; for now we touch on
        # top-bar month change and sidebar clicks.
        self._touch_timer = QTimer(self)
        self._touch_timer.timeout.connect(self._check_inactivity)
        self._touch_timer.start(60_000)  # check every minute
        self._last_touch = datetime.now()

        # -- Build the UI ----------------------------------------------------
        self._build_ui()

        # -- Initial: ensure recurring bills for current month -----------------
        self._ensure_recurring_bills()

        # Show the dashboard initially
        self._nav_to_page("dashboard")

    def _build_ui(self) -> None:
        # Main horizontal layout: sidebar | content
        central = self._central
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Sidebar takes fixed width (248px from prototype)
        sidebar_width = 248
        self._sidebar.resize(sidebar_width, self.height())

        # Content area = remaining space
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        # Top bar
        self._top_bar.resize(self.width() - sidebar_width, self._top_bar.height())
        content_layout.addWidget(self._top_bar)

        # Page stack area (scrollable)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setObjectName("pageScroll")
        self._scroll.setVisible(True)

        # Stack widget inside scroll area
        self._page_stack = QWidget()
        self._page_stack_layout = QVBoxLayout(self._page_stack)
        self._page_stack_layout.setContentsMargins(0, 0, 0, 0)
        self._page_stack_layout.setSpacing(0)
        self._page_stack.setStyleSheet("background: transparent;")
        self._scroll.setWidget(self._page_stack)

        content_layout.addWidget(self._scroll, 1)

        # Add stretch to push content up
        content_layout.addStretch(1)

        # Initially add dashboard page
        from app.ui.pages.dashboard_page import DashboardPage
        self._pages: dict[str, QWidget] = {}
        self._add_page("dashboard", DashboardPage(self._ctx, self._period))

        # Set initial sizes
        main_layout.addWidget(self._sidebar, 0)
        main_layout.addWidget(content, 1)

    def _add_page(self, key: str, page: QWidget) -> None:
        """Add a page widget to the stack, keyed by navigation identifier."""
        self._page_stack_layout.addWidget(page)
        self._pages[key] = page
        page.hide()  # hidden; shown when nav selects it

    def _nav_to_page(self, key: str) -> None:
        """Switch the visible page and update UI."""
        # Ensure recurring bills for the newly selected month
        self._ensure_recurring_bills()

        # Hide all pages
        for p in self._pages.values():
            p.hide()

        # Show the requested page
        page = self._pages.get(key)
        if page:
            page.show()
            # Update top bar title
            title_map = {
                "dashboard": "Dashboard",
                "income": "Monthly income",
                "expenses": "Household expenses",
                "udhar": "Udhar & loans",
                "reports": "Reports",
                "history": "Monthly history",
                "categories": "Categories",
                "settings": "Settings",
            }
            self._top_bar._page_title.setText(title_map.get(key, key))
            # Update eyebrow
            self._top_bar._update_eyebrow()

        # Ensure sidebar button pressed state (simple toggle)
        for k, btn in self._sidebar._nav_buttons.items():
            btn.setChecked(k == key)

    def _on_month_changed(self, month_key: str) -> None:
        """Called when the user changes the month in the top bar."""
        self._period = type(self._period).for_month(month_key)  # type: ignore[assignment]
        # Refresh all pages with new period
        for p in self._pages.values():
            if hasattr(p, "refresh_period"):
                p.refresh_period(month_key)
        # Ensure recurring bills for new month
        self._ensure_recurring_bills()

    def _on_logout(self) -> None:
        """Log out: revoke session, go back to login."""
        self._ctx.auth.logout()
        # Close main window, show login
        self.close()

    def _show_user_menu(self) -> None:
        """Placeholder for user menu (change password, etc.)."""
        pass

    def _on_inactivity_timeout(self) -> None:
        """Called by the touch-timer watchdog; if no activity seen, lock session."""
        now = datetime.now()
        delta = now - self._last_touch
        timeout_min = self._ctx.settings.session_timeout_minutes()
        if delta > timedelta(minutes=timeout_min):
            self._lock_session()

    def _check_inactivity(self) -> None:
        """Refresh the _last_touch timestamp if we detect user interaction.
        In a full UI we'd install event filters on all widgets; for prototype
        we just nudge the timer based on known interaction points."""
        # For now, we rely on the timeout timer alone.
        pass

    def _lock_session(self) -> None:
        """Lock the session – show password re-confirmation overlay."""
        self._sidebar.setVisible(False)
        self._top_bar.setVisible(False)
        # Hide all pages
        for p in self._pages.values():
            p.hide()

        # Show lock overlay dialog
        if self._ctx.auth.is_authenticated:
            ok = self._show_lock_overlay()
            if ok:
                # User re-entered password correctly
                self._ctx.auth.unlock()
                # Reveal UI
                self._sidebar.setVisible(True)
                self._top_bar.setVisible(True)
                # Refresh to current period
                self._nav_to_page(self._period.month or "dashboard")
            else:
                # User failed – sign out
                self._ctx.auth.logout()
                self.close()
        else:
            # No active session; go to login
            self.close()

    def _show_lock_overlay(self) -> bool:
        """Show the modal lock password prompt. Returns True if verified."""
        dlg = LockOverlayDialog(parent=self)
        result = dlg.exec()
        if result == QDialog.Accepted:
            pw = dlg.password()
            # Verify against current user's password
            # The AuthService.confirm_password checks the stored password
            from app.services.auth_service import AuthService
            if self._ctx.auth.confirm_password(pw):
                return True
            else:
                show_toast(self, "Incorrect password.", tone="danger")
                return False
        return False

    def _ensure_recurring_bills(self) -> None:
        """Generate recurring fixed bills for the current month if permitted."""
        # Only the actor (signed-in user) can trigger this; admin always can.
        if self._ctx.auth.is_authenticated:
            created = self._ctx.ensure_recurring_bills(self._period.month or current_month())
            if created > 0:
                show_toast(
                    self,
                    f"Generated {created} recurring bill(s) for {self._period.label or self._period.month}.",
                    tone="ok",
                )

    def _show_bacckup_reminder(self) -> None:
        """Check backup status and show a toast reminder if due."""
        # Not fully implemented – just a stub
        pass

    # ---------------------------------------------------------------------
    # Event handlers
    # ---------------------------------------------------------------------

    def touch_activity(self) -> None:
        """Call this whenever the user interacts with the UI (clicks nav,
        changes month, etc.). Resets the inactivity timer."""
        self._last_touch = datetime.now()

    def _on_inactivity_timeout(self) -> None:
        """Inactivity timeout – lock the session."""
        self._lock_session()

    def _on_logout(self) -> None:
        self._ctx.auth.logout()
        self.close()

    # ---------------------------------------------------------------------
    # Period / page management
    # ---------------------------------------------------------------------

    def _on_month_changed(self, month_key: str) -> None:
        self._top_bar._on_month_changed(month_key)

    # ---------------------------------------------------------------------
    # Backup reminder (stub)
    # ---------------------------------------------------------------------

    def closeEvent(self, event) -> None:
        """Ensure proper cleanup on close."""
        self._inactivity_timer.stop()
        self._touch_timer.stop()
        super().closeEvent(event)


# -----------------------------------------------------------------------
# Helper: open the main window from the login flow
# -----------------------------------------------------------------------

def run_main_window(context: "AppContext") -> "MainWindow":
    """Instantiate and show the MainWindow, hiding the login widget.

    Returns the MainWindow instance."""
    w = MainWindow(context)
    w.show()
    return w