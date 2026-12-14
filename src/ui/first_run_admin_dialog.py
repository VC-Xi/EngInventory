"""First-run setup: create the first administrator.

Shown once by main() when the database has no active administrator (a fresh
install). There is no built-in default password: the person installing the app
chooses the admin username and password here.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
)

from src.db.db_manager import DB_PATH
from src.services.user_roles import create_first_admin, has_admin


class FirstRunAdminDialog(QDialog):
    def __init__(self, db_path: str | Path = DB_PATH, parent=None) -> None:
        super().__init__(parent)
        self.db_path = db_path
        self.setWindowTitle("EngInventory - First-time setup")
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Welcome! No administrator account exists yet.\n"
                "Create one now. You will use it to add equipment and manage users."
            )
        )

        form = QFormLayout()
        self.username = QLineEdit()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirm = QLineEdit()
        self.confirm.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Admin username:", self.username)
        form.addRow("Password (8+ characters):", self.password)
        form.addRow("Confirm password:", self.confirm)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Create administrator")
        buttons.accepted.connect(self._create)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _create(self) -> None:
        if self.password.text() != self.confirm.text():
            QMessageBox.warning(self, "First-time setup", "The two passwords do not match.")
            return
        try:
            create_first_admin(self.username.text(), self.password.text(), db_path=self.db_path)
        except (ValueError, PermissionError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "First-time setup", str(exc))
            return
        self.accept()


def run_first_time_setup(db_path: str | Path = DB_PATH) -> bool:
    """Return True when an administrator exists (already, or just created)."""
    if has_admin(db_path):
        return True
    return FirstRunAdminDialog(db_path).exec() == QDialog.DialogCode.Accepted
