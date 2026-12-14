"""Admin "Users" tab (built in code): create accounts, activate / deactivate,
change role. Uses user_roles.create_user_by_admin / set_user_active /
change_user_role / list_users. Every one of those re-checks admin rights in
the database, and refuses to remove or deactivate the last administrator.

This is how to make more administrators: Add user -> role "admin".
(The very first administrator is created by the first-run setup dialog.)
"""

from __future__ import annotations

import sqlite3
from typing import Optional

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.db.db_manager import DB_PATH
from src.dsa.sorting import merge_sort
from src.services.user_roles import (
    ALL_ROLES,
    change_user_role,
    create_user_by_admin,
    list_users,
    set_user_active,
)

TAB_TITLE = "Users"
COLUMNS = ("Username", "Role", "Status", "Created")


def _db(main_win):
    return getattr(main_win, "db_path", DB_PATH)


def _admin_id(main_win) -> str:
    return str((getattr(main_win, "current_user", None) or {}).get("user_id", ""))


class AddUserDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add user")
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.username = QLineEdit()
        self.username.setPlaceholderText("Students: YY-Y-NNNNN, e.g. 25-1-00091")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.role = QComboBox()
        self.role.addItems(ALL_ROLES)
        form.addRow("Username / ID:", self.username)
        form.addRow("Password (8+ chars):", self.password)
        form.addRow("Role:", self.role)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class UsersTab(QWidget):
    def __init__(self, main_win) -> None:
        super().__init__()
        self.main_win = main_win
        self.users: list[dict] = []
        root = QVBoxLayout(self)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        root.addWidget(self.table)

        row = QHBoxLayout()
        self.add_btn = QPushButton("Add user...")
        self.add_btn.clicked.connect(self._add)
        self.toggle_btn = QPushButton("Deactivate")
        self.toggle_btn.clicked.connect(self._toggle_active)
        self.role_btn = QPushButton("Change role...")
        self.role_btn.clicked.connect(self._change_role)
        for btn in (self.add_btn, self.toggle_btn, self.role_btn):
            row.addWidget(btn)
        row.addStretch(1)
        root.addLayout(row)

        self.reload()

    # ------------------------------------------------------------- data
    def _selected(self) -> Optional[dict]:
        r = self.table.currentRow()
        return self.users[r] if 0 <= r < len(self.users) else None

    def reload(self) -> None:
        keep = (self._selected() or {}).get("user_id")
        try:
            users = list_users(_admin_id(self.main_win), db_path=_db(self.main_win))
        except (PermissionError, sqlite3.Error) as exc:
            QMessageBox.warning(self, TAB_TITLE, str(exc))
            return
        # Admins first, then by name (stable merge sort, two passes).
        users = merge_sort(users, lambda u: u["username"].lower())
        self.users = merge_sort(users, lambda u: 0 if u["role"] == "admin" else 1)

        self.table.blockSignals(True)
        self.table.setRowCount(len(self.users))
        for r, u in enumerate(self.users):
            values = (
                u["username"],
                u["role"],
                "Active" if u["is_active"] else "Deactivated",
                str(u["created_at"])[:10],
            )
            for c, text in enumerate(values):
                self.table.setItem(r, c, QTableWidgetItem(text))
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setStretchLastSection(True)
        select = next((i for i, u in enumerate(self.users) if u["user_id"] == keep), -1)
        if select >= 0:
            self.table.selectRow(select)
        else:
            self.table.clearSelection()
            self.table.setCurrentCell(-1, -1)
        self.table.blockSignals(False)
        self._update_buttons()

    def _update_buttons(self) -> None:
        user = self._selected()
        mine = user is not None and user["user_id"] == _admin_id(self.main_win)
        self.toggle_btn.setEnabled(user is not None and not mine)
        self.role_btn.setEnabled(user is not None and not mine)
        if user is not None:
            self.toggle_btn.setText("Deactivate" if user["is_active"] else "Activate")

    # ---------------------------------------------------------- actions
    def _add(self) -> None:
        dialog = AddUserDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            account = create_user_by_admin(
                _admin_id(self.main_win),
                dialog.username.text(),
                dialog.password.text(),
                dialog.role.currentText(),
                db_path=_db(self.main_win),
            )
        except (ValueError, PermissionError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "Add user", str(exc))
            return
        self.reload()
        QMessageBox.information(self, "Add user", f"Created {account['role']} account '{account['username']}'.")

    def _toggle_active(self) -> None:
        user = self._selected()
        if user is None:
            return
        make_active = not user["is_active"]
        verb = "activate" if make_active else "deactivate"
        if QMessageBox.question(self, "Users", f"Really {verb} '{user['username']}'?") != QMessageBox.StandardButton.Yes:
            return
        try:
            set_user_active(_admin_id(self.main_win), user["user_id"], make_active, db_path=_db(self.main_win))
        except (ValueError, PermissionError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "Users", str(exc))
            return
        self.reload()

    def _change_role(self) -> None:
        user = self._selected()
        if user is None:
            return
        roles = [r for r in ALL_ROLES if r != user["role"]]
        from PySide6.QtWidgets import QInputDialog

        role, ok = QInputDialog.getItem(
            self, "Change role", f"New role for '{user['username']}':", roles, 0, False
        )
        if not ok:
            return
        try:
            change_user_role(_admin_id(self.main_win), user["user_id"], role, db_path=_db(self.main_win))
        except (ValueError, PermissionError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "Users", str(exc))
            return
        self.reload()


def setup_users_tab(main_win) -> None:
    """Add the Users tab (admins only). Call after setup_returns_review_tab."""
    if (getattr(main_win, "current_user", None) or {}).get("role") != "admin":
        return
    tabs = main_win.findChild(QTabWidget, "overdue_tab")
    if tabs is None:
        return
    tab = UsersTab(main_win)
    main_win.users_tab = tab
    tabs.addTab(tab, TAB_TITLE)
    tabs.currentChanged.connect(lambda _i: tab.reload() if tabs.currentWidget() is tab else None)
