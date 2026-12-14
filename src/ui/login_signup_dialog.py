from pathlib import Path
from PySide6.QtCore import QFile
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import QDialog, QLineEdit, QMessageBox, QVBoxLayout

from src.db.db_manager import DB_PATH
from src.services.user_roles import authenticate_user, register_user


def _bind_password_toggle(
    line_edit: QLineEdit,
    toggle_btn,
    *,
    extra_edits: list[QLineEdit] | None = None,
) -> None:
    targets = [line_edit] + (extra_edits or [])
    for edit in targets:
        edit.setEchoMode(QLineEdit.EchoMode.Password)

    toggle_btn.setCheckable(True)
    toggle_btn.setChecked(False)
    toggle_btn.setText("Show")

    def on_toggled(checked: bool) -> None:
        mode = QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        for edit in targets:
            edit.setEchoMode(mode)
        toggle_btn.setText("Hide" if checked else "Show")

    toggle_btn.toggled.connect(on_toggled)


class LoginDialog(QDialog):
    def __init__(self, ui_path: str | Path, db_path: str | Path = DB_PATH, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.authenticated_user: dict | None = None

        ui_file = QFile(str(ui_path))
        if not ui_file.open(QFile.OpenModeFlag.ReadOnly):
            raise RuntimeError(f"Could not open UI file: {ui_path}")

        loader = QUiLoader()
        self.ui = loader.load(ui_file)
        ui_file.close()

        if self.ui is None:
            raise RuntimeError(f"Failed to load UI from: {ui_path}")

        self.setWindowTitle(self.ui.windowTitle() or "Login")
        self.setFixedSize(600, 350)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.ui)
        self.ui.show()

        # Start on Login page (index 0)
        self.ui.stackedWidget.setCurrentIndex(0)

        # Page navigation
        self.ui.signup_btn.clicked.connect(lambda: self.ui.stackedWidget.setCurrentIndex(1))
        self.ui.back_to_login_btn.clicked.connect(self._go_to_login)

        # Password show/hide toggles
        _bind_password_toggle(self.ui.loginPassword_Input, self.ui.showLoginPassword_btn)
        _bind_password_toggle(
            self.ui.signup_password_input,
            self.ui.showSignupPassword_btn,
            extra_edits=[self.ui.confirm_password_Input],
        )

        # Login & Sign Up actions
        self.ui.login_btn.clicked.connect(self._handle_login)
        self.ui.signedup_btn.clicked.connect(self._handle_signup)

    def _go_to_login(self) -> None:
        self.ui.showSignupPassword_btn.setChecked(False)
        self.ui.stackedWidget.setCurrentIndex(0)

    def _handle_login(self) -> None:
        username = self.ui.loginID_Input.text().strip()
        password = self.ui.loginPassword_Input.text()

        if not username or not password:
            QMessageBox.warning(self, "Login", "Please enter both username and password.")
            return

        user = authenticate_user(username=username, password=password, db_path=self.db_path)
        if user is None:
            QMessageBox.warning(
                self,
                "Login Failed",
                "Invalid username or password, or your account is inactive.",
            )
            return

        self.authenticated_user = user
        self.accept()

    def _handle_signup(self) -> None:
        username = self.ui.username_input_text.text().strip()
        password = self.ui.signup_password_input.text()
        confirm_password = self.ui.confirm_password_Input.text()
        role = self.ui.role_box.currentText().strip().lower()

        if not username:
            QMessageBox.warning(self, "Sign Up", "Please enter a username.")
            return

        if len(password) < 8 or not password.strip():
            QMessageBox.warning(
                self,
                "Sign Up",
                "Password must be at least 8 characters and not blank.",
            )
            return

        if password != confirm_password:
            QMessageBox.warning(self, "Sign Up", "Passwords do not match.")
            self.ui.confirm_password_Input.clear()
            self.ui.confirm_password_Input.setFocus()
            return

        if role not in ("student", "faculty"):
            QMessageBox.warning(self, "Sign Up", "Please select a valid role (student or faculty).")
            return

        try:
            created = register_user(
                username=username,
                password=password,
                role=role,
                db_path=self.db_path,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Sign Up Failed", str(exc))
            return

        QMessageBox.information(
            self,
            "Account Created",
            f"Account '{created['username']}' ({created['role']}) created. You can now log in.",
        )

        # Reset sign-up fields, prefill login username, and switch back to Login
        self.ui.username_input_text.clear()
        self.ui.signup_password_input.clear()
        self.ui.confirm_password_Input.clear()
        self.ui.showSignupPassword_btn.setChecked(False)
        self.ui.loginID_Input.setText(created["username"])
        self.ui.loginPassword_Input.clear()
        self.ui.showLoginPassword_btn.setChecked(False)
        self.ui.loginPassword_Input.setFocus()
        self.ui.stackedWidget.setCurrentIndex(0)