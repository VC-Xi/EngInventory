"""Admin "Returns Review" tab: see every loan and verify returned equipment.

Layout
    filter + table          Pending returns / Active loans / Returned history / All loans
    top box   (read-only)   loan and return-request information
    bottom box (editable)   condition, quantity received, notes, Submit

Submit calls services.return_verification.verify_return, which updates stock,
the waitlist, the returns report table, notifications and the audit log in one
transaction. The id of the return is pushed on main_win.undo_stack (D5) so
Ctrl+Z / the Undo button can reverse it (F9).

DSAs used: merge_sort (table order), binary_search (find a loan by ID), Stack (undo).
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QAbstractItemView,
    QWidget,
)

from src.db.db_manager import DB_PATH
from src.dsa.binary_search import binary_search
from src.dsa.sorting import merge_sort
from src.dsa.stack import Stack
from src.services.return_verification import (
    CONDITIONS,
    get_loans_for_review,
    undo_return,
    verify_return,
)

VIEWS = (
    ("Pending returns", "pending"),
    ("Active loans", "active"),
    ("Returned history", "history"),
    ("All loans", "all"),
)
COLUMNS = ("Loan ID", "Item", "Borrower", "Qty", "Borrowed", "Due", "Status")
OVERDUE_COLOR = QColor("#c0392b")
TAB_TITLE = "Returns Review"


def _db(main_win):
    return getattr(main_win, "db_path", DB_PATH)


def _admin_id(main_win) -> str:
    return str((getattr(main_win, "current_user", None) or {}).get("user_id", ""))


def _is_admin(main_win) -> bool:
    return (getattr(main_win, "current_user", None) or {}).get("role") == "admin"


def _status_text(loan: dict) -> str:
    if loan["status"] == "returned":
        return f"Returned ({loan.get('return_condition') or 'n/a'})"
    if loan["state"] == "return":
        return "Return requested"
    return "Borrowed"


def _is_overdue(loan: dict) -> bool:
    return loan["status"] == "active" and str(loan["due_at"])[:10] < date.today().isoformat()


class ReturnsReview(QWidget):
    """The tab's widgets and behaviour. Kept in a class so the state is tidy."""

    def __init__(self, main_win) -> None:
        super().__init__()
        self.main_win = main_win
        self.loans: list[dict] = []
        self.current: Optional[dict] = None
        self._build()
        self.reload()

    # ------------------------------------------------------------ build
    def _build(self) -> None:
        root = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel("Show:"))
        self.view_combo = QComboBox()
        for label, key in VIEWS:
            self.view_combo.addItem(label, key)
        self.view_combo.currentIndexChanged.connect(lambda _=0: self.reload())
        top.addWidget(self.view_combo)
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("Find loan ID (exact), press Enter")
        self.find_edit.setClearButtonEnabled(True)
        self.find_edit.setMinimumWidth(280)
        self.find_edit.returnPressed.connect(self._find_loan)
        top.addWidget(self.find_edit)
        top.addStretch(1)
        self.count_label = QLabel("")
        top.addWidget(self.count_label)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.reload)
        top.addWidget(refresh)
        root.addLayout(top)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self._on_select)
        root.addWidget(self.table, 3)

        # ---- top: read-only information
        info_box = QGroupBox("Loan and return request (read-only)")
        form = QFormLayout(info_box)
        self.info: dict[str, QLabel] = {}
        for key, caption in (
            ("item", "Item"),
            ("borrower", "Borrower"),
            ("reason", "Reason for borrowing"),
            ("qty", "Quantity borrowed"),
            ("borrowed", "Borrowed on"),
            ("due", "Due date"),
            ("status", "Status"),
            ("recorded", "Recorded return"),
        ):
            label = QLabel("-")
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(caption + ":", label)
            self.info[key] = label
        root.addWidget(info_box, 2)

        # ---- bottom: what the admin may edit
        verify_box = QGroupBox("Verify what was actually received")
        row = QHBoxLayout(verify_box)
        self.condition_combo = QComboBox()
        self.condition_combo.addItems(CONDITIONS)
        self.condition_combo.currentTextChanged.connect(self._on_condition_changed)
        self.qty_spin = QSpinBox()
        self.qty_spin.setMinimum(0)
        self.notes_edit = QLineEdit()
        self.notes_edit.setPlaceholderText("Notes (optional, max 250 characters)")
        self.notes_edit.setMaxLength(250)
        self.submit_btn = QPushButton("Submit")
        self.submit_btn.clicked.connect(self._on_submit)
        row.addWidget(QLabel("Condition:"))
        row.addWidget(self.condition_combo)
        row.addWidget(QLabel("Quantity received:"))
        row.addWidget(self.qty_spin)
        row.addWidget(self.notes_edit, 1)
        row.addWidget(self.submit_btn)
        root.addWidget(verify_box)

        self._set_verify_enabled(False)

    # ------------------------------------------------------------- data
    def reload(self, select_loan_id: Optional[str] = None) -> None:
        view = self.view_combo.currentData()
        keep = select_loan_id or (self.current["loan_id"] if self.current else None)
        try:
            loans = get_loans_for_review(view, db_path=_db(self.main_win))
        except sqlite3.Error as exc:
            QMessageBox.warning(self, TAB_TITLE, f"Could not read the loans:\n{exc}")
            return

        # Stable merge sort: earliest due date first (most overdue on top).
        self.loans = merge_sort(loans, lambda loan: str(loan["due_at"]))
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.loans))
        for r, loan in enumerate(self.loans):
            values = (
                loan["loan_id"],
                loan["item_name"],
                f"{loan['borrower_name']} ({loan['role']})",
                str(loan["quantity"]),
                str(loan["borrowed_at"])[:10],
                str(loan["due_at"])[:10],
                _status_text(loan),
            )
            for c, text in enumerate(values):
                cell = QTableWidgetItem(text)
                if _is_overdue(loan):
                    cell.setForeground(QBrush(OVERDUE_COLOR))
                self.table.setItem(r, c, cell)
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setStretchLastSection(True)

        row_to_select = -1
        for r, loan in enumerate(self.loans):
            if loan["loan_id"] == keep:
                row_to_select = r
                break
        if row_to_select >= 0:
            self.table.selectRow(row_to_select)
        else:
            self.table.clearSelection()
            self.table.setCurrentCell(-1, -1)
        self.table.blockSignals(False)

        pending = sum(1 for loan in self.loans if loan["status"] == "active" and loan["state"] == "return")
        self.count_label.setText(f"{len(self.loans)} loan(s), {pending} awaiting verification")
        self._on_select()
        self._update_tab_title()

    def _find_loan(self, retry_in_all: bool = True) -> None:
        """Select a loan by exact ID with binary search over loans sorted by ID.

        Time: O(n log n) to sort the visible loans once, O(log n) per search.
        """
        wanted = self.find_edit.text().strip()
        if not wanted:
            return
        by_id = merge_sort(self.loans, lambda loan: loan["loan_id"])
        pos = binary_search(by_id, wanted, key=lambda loan: loan["loan_id"])
        if pos >= 0:
            for row, loan in enumerate(self.loans):
                if loan["loan_id"] == wanted:
                    self.table.selectRow(row)
                    self.table.scrollToItem(self.table.item(row, 0))
                    return
        if retry_in_all and self.view_combo.currentData() != "all":
            self.view_combo.setCurrentIndex(self.view_combo.findData("all"))  # reloads
            self._find_loan(retry_in_all=False)
            return
        QMessageBox.information(self, TAB_TITLE, "No loan with that ID was found.")

    def _update_tab_title(self) -> None:
        tabs = self.main_win.findChild(QTabWidget, "overdue_tab")
        if tabs is None:
            return
        index = tabs.indexOf(self)
        if index < 0:
            return
        try:
            pending = len(get_loans_for_review("pending", db_path=_db(self.main_win)))
        except sqlite3.Error:
            return
        tabs.setTabText(index, f"{TAB_TITLE} ({pending})" if pending else TAB_TITLE)

    def select_loan(self, loan_id: str) -> None:
        """Used by the Loans tab: jump here with a loan selected."""
        self.view_combo.blockSignals(True)
        self.view_combo.setCurrentIndex(0)  # Pending returns
        self.view_combo.blockSignals(False)
        self.reload(select_loan_id=loan_id)

    # -------------------------------------------------------- selection
    def _on_select(self) -> None:
        row = self.table.currentRow()
        self.current = self.loans[row] if 0 <= row < len(self.loans) else None
        loan = self.current

        if loan is None:
            for label in self.info.values():
                label.setText("-")
            self._set_verify_enabled(False)
            return

        late = ""
        if _is_overdue(loan):
            days = (date.today() - date.fromisoformat(str(loan["due_at"])[:10])).days
            late = f"  (overdue by {days} day(s))"
        self.info["item"].setText(f"{loan['item_name']}  [{loan['item_id']}]")
        self.info["borrower"].setText(f"{loan['borrower_name']}  [{loan['borrower_id']}], {loan['role']}")
        self.info["reason"].setText(loan["reasons_borrowed"])
        self.info["qty"].setText(str(loan["quantity"]))
        self.info["borrowed"].setText(str(loan["borrowed_at"])[:16].replace("T", " "))
        self.info["due"].setText(str(loan["due_at"])[:10] + late)
        self.info["status"].setText(_status_text(loan))

        if loan["status"] == "returned" and loan.get("return_id"):
            text = (
                f"{loan['quantity_received']} of {loan['quantity']} received, "
                f"condition {loan['return_condition']}, "
                f"{loan['quantity_missing']} missing, "
                f"{loan['days_late']} day(s) late, on {str(loan['returned_at'])[:16].replace('T', ' ')}"
            )
            if loan.get("return_notes"):
                text += f". Note: {loan['return_notes']}"
            self.info["recorded"].setText(text)
        else:
            self.info["recorded"].setText("-")

        pending = loan["status"] == "active" and loan["state"] == "return"
        self.qty_spin.setMaximum(loan["quantity"])
        self.condition_combo.setCurrentText("Good")
        self.qty_spin.setValue(loan["quantity"])
        self.notes_edit.clear()
        self._set_verify_enabled(pending)
        if not pending:
            if loan["status"] == "active":
                self.submit_btn.setToolTip("The borrower has not requested a return yet.")
            else:
                self.submit_btn.setToolTip("This loan has already been verified.")
        else:
            self.submit_btn.setToolTip("")

    def _set_verify_enabled(self, enabled: bool) -> None:
        for widget in (self.condition_combo, self.qty_spin, self.notes_edit, self.submit_btn):
            widget.setEnabled(enabled)
        if enabled:
            self._on_condition_changed(self.condition_combo.currentText())

    def _on_condition_changed(self, condition: str) -> None:
        # "Lost" means nothing came back, so the quantity is fixed at 0.
        if condition == "Lost":
            self.qty_spin.setMinimum(0)
            self.qty_spin.setValue(0)
            self.qty_spin.setEnabled(False)
        else:
            was_zero = self.qty_spin.value() == 0
            self.qty_spin.setEnabled(self.condition_combo.isEnabled())
            self.qty_spin.setMinimum(1)  # Good / Damaged: at least one unit came back
            if was_zero and self.current:
                self.qty_spin.setValue(self.current["quantity"])

    # ------------------------------------------------------------ submit
    def _on_submit(self) -> None:
        loan = self.current
        if loan is None:
            return
        condition = self.condition_combo.currentText()
        received = self.qty_spin.value()
        missing = loan["quantity"] - received

        message = (
            f"Item: {loan['item_name']}\nBorrower: {loan['borrower_name']}\n\n"
            f"Condition: {condition}\nReceived: {received} of {loan['quantity']}"
        )
        if missing:
            message += f"\n{missing} unit(s) will be written off as missing."
        if condition == "Damaged":
            message += "\nDamaged units will NOT go back into available stock."
        message += "\n\nSubmit this verification?"
        if QMessageBox.question(self, "Verify return", message) != QMessageBox.StandardButton.Yes:
            return

        try:
            result = verify_return(
                loan["loan_id"],
                _admin_id(self.main_win),
                condition,
                received,
                self.notes_edit.text(),
                db_path=_db(self.main_win),
            )
        except (ValueError, PermissionError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "Verify return", str(exc))
            return

        self.main_win.undo_stack.push(result["return_id"])  # D5: Ctrl+Z reverses it
        _sync_everything(self.main_win, result["item_id"])

        text = result["message"]
        if result["promoted_entries"]:
            text += f"\n{len(result['promoted_entries'])} waitlist request(s) are now ready for collection."
        QMessageBox.information(self, "Verify return", text)


# ------------------------------------------------------------ shared sync
def _sync_everything(main_win, item_id: Optional[str]) -> None:
    """Refresh stock, loans, browse list, review table and notifications."""
    synced = getattr(main_win, "on_borrow_synced", None)
    if synced is not None:
        synced({"item_id": item_id})  # loans tab: reloads item stock + loans + waitlists + browse
    review = getattr(main_win, "returns_review", None)
    if review is not None:
        review.reload()
    refresh_notifications = getattr(main_win, "refresh_notifications", None)
    if refresh_notifications is not None:
        refresh_notifications()


# ------------------------------------------------------------------ undo
def undo_last_return(main_win) -> None:
    """Reverse the most recent verified return (F9). Admin only."""
    if not _is_admin(main_win):
        QMessageBox.information(main_win, "Undo", "Only an administrator can undo a return.")
        return
    stack: Stack = main_win.undo_stack
    if stack.is_empty():
        QMessageBox.information(main_win, "Undo", "There is no return to undo in this session.")
        return

    return_id = stack.peek()
    if QMessageBox.question(
        main_win, "Undo last return",
        "Reverse the most recent return? Stock and the waitlist go back to how they were.",
    ) != QMessageBox.StandardButton.Yes:
        return

    try:
        result = undo_return(return_id, _admin_id(main_win), db_path=_db(main_win))
    except (ValueError, PermissionError, sqlite3.Error) as exc:
        QMessageBox.warning(main_win, "Undo last return", str(exc))
        return

    stack.pop()
    _sync_everything(main_win, result["item_id"])
    review: Optional[ReturnsReview] = getattr(main_win, "returns_review", None)
    if review is not None:
        review.select_loan(result["loan_id"])
    QMessageBox.information(main_win, "Undo last return", result["message"])


# ----------------------------------------------------------------- setup
def setup_returns_review_tab(main_win) -> None:
    """Add the tab (admins only) and wire the Undo button. Call after setup_loans_tab."""
    if getattr(main_win, "undo_stack", None) is None:
        main_win.undo_stack = Stack()
    main_win.undo_last_return = lambda: undo_last_return(main_win)

    undo_btn = main_win.findChild(QPushButton, "pushButton_3")
    if undo_btn is not None:
        undo_btn.setText("Undo")
        if _is_admin(main_win):
            undo_btn.clicked.connect(lambda: undo_last_return(main_win))
        else:
            undo_btn.setEnabled(False)
            undo_btn.setToolTip("Only an administrator can undo a return.")

    if not _is_admin(main_win):
        return

    tabs = main_win.findChild(QTabWidget, "overdue_tab")
    if tabs is None:
        return

    review = ReturnsReview(main_win)
    main_win.returns_review = review
    tabs.addTab(review, TAB_TITLE)
    review._update_tab_title()

    def open_review(loan_id: str) -> None:
        tabs.setCurrentWidget(review)
        review.select_loan(loan_id)

    main_win.open_return_review = open_review
    tabs.currentChanged.connect(lambda _i: review.reload() if tabs.currentWidget() is review else None)

    previous = getattr(main_win, "refresh_ui_views", None)

    def refresh_all() -> None:
        if previous is not None:
            previous()
        review.reload()

    main_win.refresh_ui_views = refresh_all
