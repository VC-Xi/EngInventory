"""Notifications tab (built in code, added to the main tab widget for every user).

Shows the rows of the `notifications` table for the logged-in user, with an
unread counter in the tab title. Borrowers also get a "My waitlist requests"
box where a request that is ready can be claimed (waitlist.claim_waitlist_request)
and any request can be cancelled (waitlist.cancel_waitlist_request).

Admins get a notification whenever a borrower requests a return.
"""

from __future__ import annotations

import sqlite3
from typing import Optional

from PySide6.QtCore import QDate, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QDateEdit,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from src.db.db_manager import DB_PATH
from src.services import notification_service as notes
from src.services.borrow import MAX_BORROW_DAYS
from src.services.waitlist import cancel_waitlist_request, claim_waitlist_request

TAB_TITLE = "Notifications"
POLL_MS = 15_000  # check for new notifications every 15 seconds (cheap indexed query)


def _db(main_win):
    return getattr(main_win, "db_path", DB_PATH)


def _user(main_win) -> dict:
    return getattr(main_win, "current_user", None) or {}


class NotificationsTab(QWidget):
    def __init__(self, main_win) -> None:
        super().__init__()
        self.main_win = main_win
        self.user_id = str(_user(main_win).get("user_id", ""))
        self.is_admin = _user(main_win).get("role") == "admin"
        self.rows: list[dict] = []
        self.waits: list[dict] = []
        self._build()
        self.refresh()

    # ------------------------------------------------------------ build
    def _build(self) -> None:
        root = QVBoxLayout(self)

        bar = QHBoxLayout()
        self.unread_only = QCheckBox("Unread only")
        self.unread_only.toggled.connect(lambda _=False: self.refresh())
        bar.addWidget(self.unread_only)
        bar.addStretch(1)
        self.mark_btn = QPushButton("Mark as read")
        self.mark_btn.clicked.connect(self._mark_selected)
        self.mark_all_btn = QPushButton("Mark all as read")
        self.mark_all_btn.clicked.connect(self._mark_all)
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh)
        for btn in (self.mark_btn, self.mark_all_btn, refresh_btn):
            bar.addWidget(btn)
        root.addLayout(bar)

        body = QHBoxLayout()
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._on_select)
        body.addWidget(self.list, 2)
        self.detail = QTextBrowser()
        self.detail.setPlaceholderText("Select a notification to read it.")
        body.addWidget(self.detail, 3)
        root.addLayout(body, 3)

        # Waitlist box (borrowers only; admins cannot borrow)
        self.wait_box = QGroupBox("My waitlist requests")
        wl = QVBoxLayout(self.wait_box)
        self.wait_list = QListWidget()
        self.wait_list.currentRowChanged.connect(self._on_wait_select)
        wl.addWidget(self.wait_list)
        row = QHBoxLayout()
        row.addWidget(QLabel("Return by:"))
        self.due_edit = QDateEdit()
        self.due_edit.setCalendarPopup(True)
        today = QDate.currentDate()
        self.due_edit.setMinimumDate(today)
        self.due_edit.setMaximumDate(today.addDays(MAX_BORROW_DAYS))
        self.due_edit.setDate(today.addDays(MAX_BORROW_DAYS))
        row.addWidget(self.due_edit)
        row.addStretch(1)
        self.claim_btn = QPushButton("Claim")
        self.claim_btn.clicked.connect(self._claim)
        self.cancel_btn = QPushButton("Cancel request")
        self.cancel_btn.clicked.connect(self._cancel)
        row.addWidget(self.claim_btn)
        row.addWidget(self.cancel_btn)
        wl.addLayout(row)
        root.addWidget(self.wait_box, 2)
        self.wait_box.setVisible(not self.is_admin)

    # ------------------------------------------------------------- data
    def refresh(self) -> None:
        keep = self._selected_id()
        try:
            self.rows = notes.get_notifications(
                self.user_id, unread_only=self.unread_only.isChecked(), db_path=_db(self.main_win)
            )
            self.waits = [] if self.is_admin else notes.get_my_waitlist(self.user_id, db_path=_db(self.main_win))
            unread = notes.count_unread(self.user_id, db_path=_db(self.main_win))
        except sqlite3.Error:
            return  # a locked/restoring DB must never crash the timer

        self.list.blockSignals(True)
        self.list.clear()
        bold = QFont()
        bold.setBold(True)
        for n in self.rows:
            stamp = str(n["date"])[:16].replace("T", " ")
            item = QListWidgetItem(f"{n['title']}   ({stamp})")
            if not n["is_read"]:
                item.setFont(bold)
            self.list.addItem(item)
        select = next((i for i, n in enumerate(self.rows) if n["notif_id"] == keep), -1)
        self.list.setCurrentRow(select)
        self.list.blockSignals(False)
        self._on_select(select)

        self.wait_list.clear()
        for w in self.waits:
            state = "READY - claim it" if w["status"] == "ready" else "waiting in queue"
            self.wait_list.addItem(f"{w['item_name']} x{w['quantity']}  -  {state}")
        self._on_wait_select(self.wait_list.currentRow())

        self._set_tab_title(unread)
        review = getattr(self.main_win, "returns_review", None)
        if review is not None:
            review._update_tab_title()  # admins: pending-return counter

    def _set_tab_title(self, unread: int) -> None:
        tabs = self.main_win.findChild(QTabWidget, "overdue_tab")
        if tabs is None:
            return
        index = tabs.indexOf(self)
        if index >= 0:
            tabs.setTabText(index, f"{TAB_TITLE} ({unread})" if unread else TAB_TITLE)

    # -------------------------------------------------------- selection
    def _selected_id(self) -> Optional[str]:
        row = self.list.currentRow()
        return self.rows[row]["notif_id"] if 0 <= row < len(self.rows) else None

    def _on_select(self, row: int) -> None:
        if not (0 <= row < len(self.rows)):
            self.detail.clear()
            self.mark_btn.setEnabled(False)
            return
        n = self.rows[row]
        stamp = str(n["date"])[:16].replace("T", " ")
        self.detail.setHtml(
            f"<h3>{_esc(n['title'])}</h3><p><i>{stamp}</i></p><p>{_esc(n['message'])}</p>"
        )
        self.mark_btn.setEnabled(not n["is_read"])

    def _on_wait_select(self, row: int) -> None:
        ready = 0 <= row < len(self.waits) and self.waits[row]["status"] == "ready"
        has = 0 <= row < len(self.waits)
        self.claim_btn.setEnabled(ready)
        self.due_edit.setEnabled(ready)
        self.cancel_btn.setEnabled(has)

    # ---------------------------------------------------------- actions
    def _mark_selected(self) -> None:
        notif_id = self._selected_id()
        if notif_id:
            notes.mark_read(notif_id, self.user_id, db_path=_db(self.main_win))
            self.refresh()

    def _mark_all(self) -> None:
        notes.mark_all_read(self.user_id, db_path=_db(self.main_win))
        self.refresh()

    def _selected_wait(self) -> Optional[dict]:
        row = self.wait_list.currentRow()
        return self.waits[row] if 0 <= row < len(self.waits) else None

    def _claim(self) -> None:
        entry = self._selected_wait()
        if entry is None:
            return
        due = self.due_edit.date().toString("yyyy-MM-dd")
        try:
            result = claim_waitlist_request(entry["entry_id"], self.user_id, due, db_path=_db(self.main_win))
        except (ValueError, PermissionError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "Claim request", str(exc))
            return
        self._after_change(result["item_id"])
        QMessageBox.information(self, "Claim request", f"{result['message']}\nDue: {result['due_at']}")

    def _cancel(self) -> None:
        entry = self._selected_wait()
        if entry is None:
            return
        if QMessageBox.question(
            self, "Cancel request", f"Cancel your request for {entry['item_name']}?"
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            result = cancel_waitlist_request(entry["entry_id"], self.user_id, db_path=_db(self.main_win))
        except (ValueError, PermissionError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "Cancel request", str(exc))
            return
        self._after_change(entry["item_id"])
        QMessageBox.information(self, "Cancel request", result["message"])

    def _after_change(self, item_id: str) -> None:
        synced = getattr(self.main_win, "on_borrow_synced", None)
        if synced is not None:
            synced({"item_id": item_id})
        self.refresh()


def _esc(text: str) -> str:
    return (
        str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")
    )


# ----------------------------------------------------------------- setup
def setup_notifications_tab(main_win) -> None:
    """Add the Notifications tab and keep it fresh. Call after setup_loans_tab."""
    tabs = main_win.findChild(QTabWidget, "overdue_tab")
    if tabs is None:
        return

    tab = NotificationsTab(main_win)
    main_win.notifications_tab = tab
    tabs.addTab(tab, TAB_TITLE)
    tab.refresh()  # now that it has an index, show the unread count in the title

    main_win.refresh_notifications = tab.refresh
    tabs.currentChanged.connect(lambda _i: tab.refresh() if tabs.currentWidget() is tab else None)

    # Wrap the hooks other controllers call so everything stays in step.
    for hook in ("refresh_ui_views",):
        previous = getattr(main_win, hook, None)

        def wrapped(*args, _previous=previous, **kwargs):
            if _previous is not None:
                _previous(*args, **kwargs)
            tab.refresh()

        setattr(main_win, hook, wrapped)

    timer = QTimer(main_win)
    timer.setInterval(POLL_MS)
    timer.timeout.connect(tab.refresh)
    timer.start()
    main_win.notifications_timer = timer
