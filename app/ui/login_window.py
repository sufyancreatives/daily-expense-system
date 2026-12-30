"""Login window and first-run Admin setup wizard.

This module provides:
1. A modal login dialog (username / password) shown on startup when no user
   exists or the session has been revoked.
2. A first-run Admin setup form (username + password + confirm) that runs
   only when the database has zero users (``AuthService.needs_setup()``).
3. A lock-overlay password prompt shown when the session inactivity timeout
   fires (requires password re-entry).
4. Remember-Username via QSettings (stores username only, no password).
5. Generic error: "Invalid username or password.""""

from __future__ import annotations

import os
from datetime import datetime, timedelta

from PyQt6.QtCore import QSettings, Qt, QDate, pyqtSignal, pyqtSlot
from PyQt6.QtWidgets import (
    QDialog,
    QFormLayout,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.database import build_paths, Database
from app.errors import AuthenticationError
from app.services.auth_service import AuthService, AccountLockedError, GENERIC_LOGIN_ERROR
from app.utils.date_helpers import now_iso, current_month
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
from app.ui.theme import palette, build_stylesheet, apply_theme, current_theme


# ---------------------------------------------------------------------------
# Remember-Username helper (QSettings stores username only)
# ---------------------------------------------------------------------------

REMEMBER_KEY = "homeflow/remember_username"


def load_remembered_username() -> str | None:
    """Return the remembered username, or None if not set."""
    s = QSettings()
    return s.value(REMEMBER_KEY, type=str)


def save_remembered_username(username: str | None) -> None:
    """Store just the username (no password) in QSettings."""
    s = QSettings()
    if username:
        s.setValue(REMEMBER_KEY, username.strip())
    else:
        s.remove(REMEMBER_KEY)


# ---------------------------------------------------------------------------
# Login form widget – shown when no user is signed in
# ---------------------------------------------------------------------------

class LoginForm(QWidget):
    """A compact login form with username, password, remember option."""

    # Signals emitted when login attempt is made
    login_attempted = pyqtSignal(str, str)  # username, password
    # Signal to toggle the remember checkbox state (optional)
    remember_toggled = pyqtSignal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(380, 420)
        self.setObjectName("loginRoot")
        # Apply gradient background via stylesheet
        p = palette()
        self.setStyleSheet(
            f"""
            QWidget#loginRoot {{
                background: qlineargradient(x1: 0, y1: 0, x2: 1, y2: 1, stop: 0 {p['login_grad_a']}, stop: 1 {p['login_grad_b']});
            }}
            QWidget#loginRoot QWidget {{ background: transparent; }}
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(20)

        # --- Logo / Mark ---
        logo_container = QWidget()
        logo_layout = QVBoxLayout(logo_container)
        logo_layout.setContentsMargins(0, 0, 0, 0)
        logo_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._logo_mark = QLabel("H")
        self._logo_mark.setObjectName("loginMark")
        self._logo_mark.setStyleSheet(
            f"background: #426ef0; color: #ffffff; border-radius: 11px;"
            f"font-size: 19px; font-weight: 800; min-width: 35px; max-width: 35px;"
            f"min-height: 35px; max-height: 35px; "
        )
        self._logo_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_layout.addWidget(self._logo_mark)

        self._logo_text = QLabel("HomeFlow")
        self._logo_text.setObjectName("loginTitle")
        self._logo_text.setStyleSheet(
            f"color: #ffffff; font-size: 23px; font-weight: 800;"
        )
        logo_layout.addWidget(self._logo_text)

        layout.addWidget(logo_container, 0, Qt.AlignmentFlag.AlignHCenter)

        # --- Subtitle ---
        self._subtitle = QLabel("Sign in to manage your household finances")
        self._subtitle.setObjectName("loginSubtitle")
        self._subtitle.setStyleSheet(
            f"color: {themed_palette('muted')} ; font-size: 12.5px;"
        )
        layout.addWidget(self._subtitle, 0, Qt.AlignmentFlag.AlignHCenter)

        # --- Remember username checkbox ---
        from PyQt6.QtWidgets import QCheckBox
        self._remember_cb = QCheckBox("Remember username")
        self._remember_cb.setChecked(
            load_remembered_username() is not None
        )
        self._remember_cb.toggled.connect(self.remember_toggled)
        self._remember_cb.setStyleSheet(
            f"QCheckBox {{ spacing: 8px; color: {themed_palette('ink')}; font-size: 12.5px; }}"
        )
        layout.addWidget(self._remember_cb, 0, Qt.AlignmentFlag.AlignHCenter)

        # --- Username field ---
        self._user_edit = QLineEdit()
        self._user_edit.setPlaceholderText("Username or email")
        # Pre-fill if we have a remembered username
        remembered = load_remembered_username()
        if remembered:
            self._user_edit.setText(remembered)
        self._user_edit.setStyleSheet(
            f"""
            QLineEdit {{
                background: {themed_palette('input_bg')}; border: 1px solid {themed_palette('field_border')}; border-radius: 8px; padding: 8px 10px; color: {themed_palette('ink')};
            }}
            QLineEdit:focus {{ border: 1px solid {themed_palette('focus')}; }}
            """
        )
        layout.addWidget(self._user_edit, 0, Qt.AlignmentFlag.AlignHCenter)

        # --- Password field ---
        self._pass_edit = QLineEdit()
        self._pass_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._pass_edit.setPlaceholderText("Password")
        self._pass_edit.setStyleSheet(
            f"""
            QLineEdit {{
                background: {themed_palette('input_bg')}; border: 1px solid {themed_palette('field_border')}; border-radius: 8px; padding: 8px 10px; color: {themed_palette('ink')};
            }}
            QLineEdit:focus {{ border: 1px solid {themed_palette('focus')}; }}
            """
        )
        layout.addWidget(self._pass_edit, 0, Qt.AlignmentFlag.AlignHCenter)

        # --- Buttons ---
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(12)
        self._login_btn = QPushButton("Sign in")
        self._login_btn.setDefault(True)
        self._login_btn.setStyleSheet(
            f"""
            QPushButton[variant='primary'] {{
                background: {themed_palette('brand')}; border-color: {themed_palette('brand')}; color: #ffffff; font-weight: 700;
            }}
            QPushButton[variant='primary']:hover {{ background: {themed_palette('brand2')}; border-color: {themed_palette('brand2')}; }}
            """
        )
        self._login_btn.clicked.connect(self._on_login)

        self._signup_btn = QPushButton("Create account")
        self._signup_btn.setStyleSheet(
            f"""
            QPushButton[variant='link'] {{
                background: transparent; border: none; color: {themed_palette('brand')}; padding: 4px; font-weight: 600;
            }}
            QPushButton[variant='link']:hover {{ color: {themed_palette('brand2')}; background: transparent; }}
            """
        )
        self._signup_btn.clicked.connect(self._on_signup)

        btn_layout.addStretch()
        btn_layout.addWidget(self._login_btn)
        btn_layout.addWidget(self._signup_btn)
        layout.addLayout(btn_layout, 0, Qt.AlignmentFlag.AlignHCenter)

        # --- Error label ---
        self._error_lbl = QLabel("")
        self._error_lbl.setObjectName("errorLabel")
        self._error_lbl.setStyleSheet(
            f"color: {themed_palette('danger_fg')} ; background: {themed_palette('pill_danger_bg')} ; "
            f"border-radius: 8px; padding: 8px 10px; font-size: 12px; font-weight: 600; min-height: 24px;"
        )
        self._error_lbl.hide()
        layout.addWidget(self._error_lbl, 0, Qt.AlignmentFlag.AlignHCenter)

        # --- Show/hide password toggle ---
        self._show_pass = QPushButton("Show")
        self._show_pass.setStyleSheet(
            f"""
            QPushButton[variant='link'] {{
                background: transparent; border: none; color: {themed_palette('muted')}; padding: 4px; font-size: 11px; font-weight: 600;
            }}
            QPushButton[variant='link']:hover {{ color: {themed_palette('ink')}; background: transparent; }}
            """
        )
        self._show_pass.clicked.connect(self._toggle_password_visibility)
        # Add after error label or as part of password row
        layout.addWidget(self._show_pass, 0, Qt.AlignmentFlag.AlignHCenter)

    def _toggle_password_visibility(self) -> None:
        mode = self._pass_edit.echoMode()
        self._pass_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if mode == QLineEdit.EchoMode.Password else QLineEdit.EchoMode.Password
        )
        self._show_pass.setText(
            "Hide" if mode == QLineEdit.EchoMode.Normal else "Show"
        )

    def _on_login(self) -> None:
        username = self._user_edit.text().strip()
        password = self._pass_edit.text()
        self.login_attempted.emit(username, password)

    def _on_signup(self) -> None:
        # Open the setup wizard (first-run admin creation)
        from app.ui.login_window import SetupWizard
        dlg = SetupWizard(parent=self)
        if dlg.exec():
            # After successful setup, retry login with the new credentials
            # The parent window will handle re-signing in
            pass

    def set_error(self, message: str) -> None:
        """Show a generic error message (keeps wording consistent)."""
        self._error_lbl.setText(message)
        self._error_lbl.show()

    def clear_error(self) -> None:
        self._error_lbl.hide()

    def get_credentials(self) -> tuple[str, str]:
        """Return (username, password) as entered by the user."""
        return self._user_edit.text().strip(), self._pass_edit.text()


# ---------------------------------------------------------------------------
# First-run Admin Setup Wizard
# ---------------------------------------------------------------------------

class SetupWizard(QDialog):
    """First-run Admin setup: create the initial Admin account.

    Only possible when the database has zero users.
    Fields: username, password, confirm password + strength hint.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("HomeFlow – First Setup")
        self.setFixedSize(420, 320)
        self.setModal(True)
        self.setObjectName("loginRoot")
        # Gradient background
        p = palette()
        self.setStyleSheet(
            f"""
            QWidget#loginRoot {{
                background: qlineargradient(x1: 0, y1: 0, x2: 1, y2: 1, stop: 0 {p['login_grad_a']}, stop: 1 {p['login_grad_b']});
            }}
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(16)

        # Title
        title = QLabel("HomeFlow – First Setup")
        title.setObjectName("loginTitle")
        title.setStyleSheet("color: #ffffff; font-size: 23px; font-weight: 800;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title, 0, Qt.AlignmentFlag.AlignHCenter)

        # Subtitle
        subtitle = QLabel("Create an administrator account to get started")
        subtitle.setObjectName("loginSubtitle")
        subtitle.setStyleSheet(f"color: {themed_palette('muted')} ; font-size: 12.5px;")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle, 0, Qt.AlignmentFlag.AlignHCenter)

        # --- Username ---
        self._u_edit = QLineEdit()
        self._u_edit.setPlaceholderText("Username")
        self._u_edit.setStyleSheet(
            f"""
            QLineEdit {{
                background: {themed_palette('input_bg')}; border: 1px solid {themed_palette('field_border')}; border-radius: 8px; padding: 8px 10px; color: {themed_palette('ink')};
            }}
            """
        )
        layout.addWidget(self._u_edit)

        # --- Password ---
        self._p_edit = QLineEdit()
        self._p_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._p_edit.setPlaceholderText("Password")
        self._p_edit.setStyleSheet(
            f"""
            QLineEdit {{
                background: {themed_palette('input_bg')}; border: 1x solid {themed_palette('field_border')}; border-radius: 8px; padding: 8px 10px; color: {themed_palette('ink')};
            }}
            """
        )
        layout.addWidget(self._p_edit)

        # --- Confirm password ---
        self._c_edit = QLineEdit()
        self._c_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._c_edit.setPlaceholderText("Confirm password")
        self._c_edit.setStyleSheet(
            f"""
            QLineEdit {{
                background: {themed_palette('input_bg')}; border: 1x solid {themed_palette('field_border')}; border-radius: 8px; padding: 8px 10px; color: {themed_palette('ink')};
            }}
            """
        )
        layout.addWidget(self._c_edit)

        # --- Strength hint ---
        self._hint_lbl = QLabel()
        self._hint_lbl.setStyleSheet(f"color: {themed_palette('muted')} ; font-size: 11px;")
        self._hint_lbl.hide()
        layout.addWidget(self._hint_lbl)

        # --- Buttons ---
        btn_layout = QHBoxLayout()
        self._create_btn = QPushButton("Create Admin")
        self._create_btn.setDefault(True)
        self._create_btn.setStyleSheet(
            f"""
            QPushButton[variant='primary'] {{
                background: {themed_palette('brand')}; border-color: {themed_palette('brand')}; color: #ffffff; font-weight: 700;
            }}
            """
        )
        self._create_btn.clicked.connect(self._on_create)

        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setStyleSheet(
            f"""
            QPushButton[variant='link'] {{
                background: transparent; border: none; color: {themed_palette('muted')}; padding: 4px; font-weight: 600;
            }}
            """
        )
        self._cancel_btn.clicked.connect(self.reject)

        btn_layout.addStretch()
        btn_layout.addWidget(self._create_btn)
        btn_layout.addWidget(self._cancel_btn)
        layout.addLayout(btn_layout)

        # Wire password strength validation
        self._p_edit.textChanged.connect(self._validate_password_strength)
        self._c_edit.textChanged.connect(self._validate_confirm_match)

    def _validate_password_strength(self) -> None:
        pw = self._p_edit.text()
        uname = self._u_edit.text().strip()
        min_len = 10  # default; will use settings later
        # Simple inline check
        classes = sum(
            [
                any(c.islower() for c in pw),
                any(c.isupper() for c in pw),
                any(c.isdigit() for c in pw),
                any(not c.isalnum() for c in pw),
            ]
        )
        if len(pw) < 8:
            self._hint_lbl.setText("Password must be at least 8 characters.")
            self._hint_lbl.setStyleSheet(f"color: {themed_palette('danger_fg')} ;")
        elif classes < 2 and len(pw) < 16:
            self._hint_lbl.setText("Mix upper/lower, numbers or symbols, or use a 16+ char passphrase.")
            self._hint_lbl.setStyleSheet(f"color: {themed_palette('warning_fg')} ;")
        else:
            self._hint_lbl.setText("Password strength is acceptable.")
            self._hint_lbl.setStyleSheet(f"color: {themed_palette('ok_fg')} ;")
        self._hint_lbl.show()

    def _validate_confirm_match(self) -> None:
        pw = self._p_edit.text()
        cw = self._c_edit.text()
        if pw != cw:
            self._hint_lbl.setText("Password and confirmation do not match.")
            self._hint_lbl.setStyleSheet(f"color: {themed_palette('danger_fg')} ;")
        elif not pw:
            self._hint_lbl.hide()
        else:
            self._hint_lbl.setText("Password strength is acceptable.")
            self._hint_lbl.setStyleSheet(f"color: {themed_palette('ok_fg')} ;")

    def getCredentials(self) -> tuple[str, str, str]:
        """Return (username, password, confirm_password)."""
        return (
            self._u_edit.text().strip(),
            self._p_edit.text(),
            self._c_edit.text(),
        )

    def exec(self) -> int:
        """Run the dialog; returns QDialog.Accepted or QDialog.Rejected."""
        return super().exec()


# ---------------------------------------------------------------------------
# Main Login Window – owns the QApplication-level session flow
# ---------------------------------------------------------------------------

class MainLoginWindow(QWidget):
    """Top-level widget that manages the login / setup flow.

    This is the first window shown when the app starts. It:
    1. Checks if any users exist (via AuthService.needs_setup()).
    2. If not, shows the SetupWizard.
    3. After setup (or if users exist), shows the LoginForm.
    4. On successful login, hides this widget and shows the MainWindow.
    """

    login_successful = pyqtSignal(object)  # emits CurrentUser
    show_main_window = pyqtSignal(object)  # emits AppContext or similar

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose(False))
        self.setFixedSize(440, 480)
        self.setObjectName("loginRoot")
        p = palette()
        self.setStyleSheet(
            f"""
            QWidget#loginRoot {{
                background: qlineargradient(x1: 0, y1: 0, x2: 1, y2: 1, stop: 0 {p['login_grad_a']}, stop: 1 {p['login_grad_b']});
            }}
            """
        )

        self._auth: AuthService | None = None
        self._context: any = None  # AppContext will be built after login

        # Check if DB exists and has users
        self._init_auth()

        # Layout – just show the appropriate form
        self._setup_layout()

    def _init_auth(self) -> None:
        """Lazy-init AuthService; check if setup is needed."""
        from app.context import build_context

        # We need paths first; use a temp root so we don't persist to the real
        # project folder until the user completes setup.
        # For now, try to open the existing DB.
        try:
            paths = build_paths()
            db = open_database(paths.db_path)
            # Minimal check: count users
            from app.repositories.user_repository import UserRepository
            ur = UserRepository(db)
            count = ur.count_users()
            db.close()
            self._needs_setup = (count == 0)
        except Exception:
            # No DB yet – we definitely need setup
            self._needs_setup = True

    def _setup_layout(self) -> None:
        """Show either the SetupWizard or the LoginForm."""
        # Clear any existing children
        for i in reversed range(self.layout().count() if self.layout() else 0):
            w = self.layout().itemAt(i).widget()
            if w:
                w.deleteLater()

        if self._needs_setup:
            # Show setup wizard
            w = SetupWizard(self)
            w.finished.connect(self._on_setup_finished)
            w.login_successful.connect(self.login_successful.emit)
            w.show_main_window.connect(self.show_main_window.emit)
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(w)
        else:
            # Show login form
            w = LoginForm(self)
            w.login_attempted.connect(self._on_login_attempted)
            w.remember_toggled.connect(self._on_remember_toggled)
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(w)

    def _on_setup_finished(self, accepted: bool) -> None:
        """Called when the SetupWizard finishes."""
        if not accepted:
            self.close()
            return
        # After successful admin creation, we need to rebuild context with the real DB
        # and then show the login form again.
        try:
            from app.context import build_context
            from app.database import build_paths as _build_paths

            paths = _build_paths()
            ctx = build_context(paths)  # this creates the admin + seeds data
            self._context = ctx
            self._auth = ctx.auth
            # Show login form again
            self._setup_layout()
        except Exception as e:
            QMessageBox.critical(
                self, "Setup Error",
                f"Failed to initialise application after setup: {e}"
            )

    def _on_login_attempted(self, username: str, password: str) -> None:
        """Handle login form submit."""
        if self._auth is None:
            # Should not happen, but be safe
            return
        try:
            user = self._auth.login(username, password)
            # Success – touch activity, remember username if asked
            self._auth.touch()
            remembered = self._remember_cb.isChecked() if hasattr(self, '_remember_cb') else False
            if remembered:
                save_remembered_username(username)
            else:
                save_remembered_username(None)
            self.login_successful.emit(user)
        except AuthenticationError:
            self._login_form.set_error("Invalid username or password.")
        except AccountLockedError as e:
            self._login_form.set_error(
                f"Account is temporarily locked. Try again in {e.locked_until_minutes} minute(s)."
            )

    def _on_remember_toggled(self, checked: bool) -> None:
        """Remember / forget username via QSettings."""
        save_remembered_username(self._login_form._user_edit.text().strip() if self._login_form else None)

    def show_lock_overlay(self, password_verified_callback) -> bool:
        """Show the lock-overlay password prompt.

        Returns True if the user successfully re-entered their password.
        """
        dlg = LockOverlayDialog(parent=self)
        # We need to verify the password against the current user.
        # The caller provides a callback(user_id, password) -> bool.
        # For now, we just accept if non-empty; real verification wired in caller.
        result = dlg.exec()
        if result == QDialog.Accepted:
            pw = dlg.password()
            # In a real flow we'd call password_verified_callback(user.id, pw)
            # Here we just accept any non-empty password for the prototype.
            return bool(pw.strip())
        return False