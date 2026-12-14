"""Loans & Returns tab: connects the loan_tab widgets to the services and DSAs.

DSAs used
- ActiveLoansLinkedList : every active loan, rebuilt from SQLite (main_win.active_loans_ll)
- HashTable             : loan_id -> loan, and item_id -> Item (main_win.loans_by_id / items_by_id)
- OverdueMinHeap        : active loans ordered by due date (main_win.overdue_heap)
- Queue                 : per-item waitlist (main_win.waitlist_queues, rebuilt from SQLite)
- merge_sort            : orders the loan table by due date

Services used
- borrow.request_return  (borrower asks to return)
- return_verification.verify_return (admin verifies the return in the Returns Review tab)
- notification_service.notify_admins (tells admins a return was requested)
- overdue_alert.OverdueAlertService (Overdue button)
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QBrush, QColor, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from src.db.db_manager import DB_PATH, fetch_all, fetch_one
from src.dsa.hash_table import HashTable
from src.dsa.linked_list import ActiveLoansLinkedList
from src.dsa.min_heap import OverdueMinHeap
from src.dsa.queue import Queue
from src.dsa.sorting import merge_sort
from src.services.borrow import request_return
from src.services.image_service import get_image_paths
from src.services.notification_service import notify_admins
from src.services.overdue_alert import OverdueAlertService
from src.ui.overdue_alerts_dialog import OverdueAlertDialog

# Column order must match the headers in pySide6_designer.ui (active_loans_table_2).
LOAN_COLUMNS = (
    "loan_id", "item_id", "borrower_name", "role", "borrowed_at",
    "due_at", "quantity", "reasons_borrowed", "state",
)
STATE_TEXT = {"borrow": "Borrowed", "return": "Return requested"}
OVERDUE_COLOR = QColor("#c0392b")


# ----------------------------------------------------------------- helpers
def _w(main_win, widget_type, name: str):
    return main_win.findChild(widget_type, name)


def _db(main_win):
    return getattr(main_win, "db_path", DB_PATH)


def _user(main_win) -> dict:
    return getattr(main_win, "current_user", None) or {}


def _is_admin(main_win) -> bool:
    return _user(main_win).get("role") == "admin"


def _attr(item: Any, field: str, default=None):
    if isinstance(item, dict):
        return item.get(field, default)
    return getattr(item, field, default)


# -------------------------------------------------- load DB -> DSAs
def reload_loan_structures(main_win) -> None:
    """Rebuild the linked list, loan hash table and overdue heap from SQLite."""
    rows = fetch_all(
        """
        SELECT loan_id, item_id, borrower_id, borrower_name, role, state,
               quantity, borrowed_at, due_at, reasons_borrowed,
               returned_at, status
        FROM loans
        WHERE status = 'active'
        ORDER BY borrowed_at ASC
        """,
        db_path=_db(main_win),
    )

    loans_ll = ActiveLoansLinkedList()
    loans_by_id = HashTable()
    for row in rows:
        loans_ll.insert(row)
        loans_by_id.insert(row["loan_id"], row)

    main_win.active_loans_ll = loans_ll
    main_win.loans_by_id = loans_by_id
    main_win.overdue_heap = OverdueMinHeap(items=rows)
    main_win.loans_list = list(rows)


def reload_waitlist_queues(main_win) -> None:
    """Rebuild one FIFO Queue per item from the waitlist table."""
    rows = fetch_all(
        """
        SELECT entry_id, item_id, requester_id, requester_name,
               quantity, status, requested_at
        FROM waitlist
        WHERE status IN ('waiting', 'ready')
        ORDER BY requested_at ASC, rowid ASC
        """,
        db_path=_db(main_win),
    )

    queues = getattr(main_win, "waitlist_queues", None)
    if queues is None:
        queues = main_win.waitlist_queues = {}
    queues.clear()
    for row in rows:
        queues.setdefault(row["item_id"], Queue()).enqueue(row)


def sync_item_from_db(main_win, item_id: Optional[str]) -> None:
    """Copy stock and condition from SQLite onto the shared in-memory Item."""
    if not item_id:
        return
    row = fetch_one(
        """
        SELECT quantity_total, quantity_available, condition, updated_at
        FROM items WHERE item_id = ?
        """,
        (item_id,),
        db_path=_db(main_win),
    )
    item = main_win.items_by_id.get(item_id)
    if row is None or item is None:
        return
    for key, value in row.items():
        if isinstance(item, dict):
            item[key] = value
        else:
            setattr(item, key, value)
    search = getattr(main_win, "search_service", None)
    if search is not None:
        search.invalidate()


# ------------------------------------------------------------ selection
def _selected_loan_id(main_win) -> Optional[str]:
    table = _w(main_win, QTableWidget, "active_loans_table_2")
    if table is None or table.currentRow() < 0:
        return None
    cell = table.item(table.currentRow(), 0)
    return cell.text().strip() if cell else None


def _selected_loan(main_win) -> Optional[dict]:
    loan_id = _selected_loan_id(main_win)
    by_id = getattr(main_win, "loans_by_id", None)
    if not loan_id or by_id is None:
        return None
    return by_id.get(loan_id)


# ---------------------------------------------------------------- table
def _visible_loans(main_win) -> list[dict]:
    """Admins see every active loan, borrowers only their own. Soonest due first."""
    loans = main_win.active_loans_ll.traverse()
    if not _is_admin(main_win):
        uid = _user(main_win).get("user_id")
        loans = [loan for loan in loans if loan["borrower_id"] == uid]
    return merge_sort(loans, lambda loan: loan["due_at"])  # stable, O(n log n)


def populate_loans_table(main_win) -> None:
    table = _w(main_win, QTableWidget, "active_loans_table_2")
    if table is None:
        return

    keep = _selected_loan_id(main_win)
    loans = _visible_loans(main_win)
    today = date.today().isoformat()

    table.blockSignals(True)
    table.setRowCount(len(loans))
    for row_idx, loan in enumerate(loans):
        overdue = str(loan["due_at"])[:10] < today
        for col_idx, field in enumerate(LOAN_COLUMNS):
            value = loan.get(field)
            if field == "state":
                text = STATE_TEXT.get(value, str(value))
            elif field == "borrowed_at":
                text = str(value)[:16].replace("T", " ")
            else:
                text = "" if value is None else str(value)
            cell = QTableWidgetItem(text)
            if overdue:
                cell.setForeground(QBrush(OVERDUE_COLOR))
            table.setItem(row_idx, col_idx, cell)

    restored = False
    if keep:
        for row_idx, loan in enumerate(loans):
            if loan["loan_id"] == keep:
                table.selectRow(row_idx)
                restored = True
                break
    if not restored:
        table.clearSelection()
        table.setCurrentCell(-1, -1)
    table.blockSignals(False)

    on_loan_selection_changed(main_win)


# --------------------------------------------------------- detail panels
def update_loan_detail_panel(main_win, loan: Optional[dict]) -> None:
    name_label = _w(main_win, QLabel, "detail_name_label_4")
    specs_label = _w(main_win, QLabel, "detail_specs_label_4")
    status_label = _w(main_win, QLabel, "detail_status_label_4")
    image_label = _w(main_win, QLabel, "detail_image_label_4")

    item = main_win.items_by_id.get(loan["item_id"]) if loan else None
    if loan is None or item is None:
        if name_label:
            name_label.setText("Item Name")
        if specs_label:
            specs_label.setText("Item Specs")
        if status_label:
            status_label.setText("Select a loan to view the item")
        if image_label:
            image_label.setPixmap(QPixmap())
            image_label.setText("image")
        return

    item_id = str(_attr(item, "item_id", ""))
    avail = int(_attr(item, "quantity_available", 0))
    total = int(_attr(item, "quantity_total", avail))

    if name_label:
        name_label.setText(str(_attr(item, "name", "")) or item_id)
    if specs_label:
        specs_label.setText(
            f"ID: {item_id} | Category: {_attr(item, 'category', '')}\n"
            f"Mfr/Model: {_attr(item, 'manufacturer', '')} {_attr(item, 'model', '')}\n"
            f"Serial: {_attr(item, 'serial_no', '') or ''} | "
            f"Location: {_attr(item, 'location', '')}"
        )
    if status_label:
        status_label.setText(
            f"Borrowed: {loan['quantity']} | Available: {avail} / {total} "
            f"| Condition: {_attr(item, 'condition', '')}"
        )

    if image_label:
        filename = _attr(item, "image_path") or _attr(item, "thumbnail_path")
        full_img, thumb_img = get_image_paths(filename)
        chosen = thumb_img if (thumb_img and thumb_img.is_file()) else full_img
        if chosen and chosen.is_file():
            pixmap = QPixmap(str(chosen))
            if not pixmap.isNull():
                image_label.setPixmap(
                    pixmap.scaled(
                        image_label.width() or 180,
                        image_label.height() or 140,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                return
        image_label.setPixmap(QPixmap())
        image_label.setText("No Image")


def on_loan_selection_changed(main_win) -> None:
    loan = _selected_loan(main_win)
    update_loan_detail_panel(main_win, loan)


# --------------------------------------------------------------- actions
def on_loans_changed(main_win, item_id: Optional[str] = None) -> None:
    """Call after anything that changes loans, stock or the waitlist."""
    sync_item_from_db(main_win, item_id)
    reload_loan_structures(main_win)
    reload_waitlist_queues(main_win)
    populate_loans_table(main_win)

    if getattr(main_win, "search_service", None) is not None:
        from src.ui.browse_tab_controller import refresh_browse_results

        refresh_browse_results(main_win)


def on_return_clicked(main_win) -> None:
    """Borrowers request a return. Admins are sent to the Returns Review tab."""
    loan = _selected_loan(main_win)
    if loan is None:
        QMessageBox.warning(main_win, "Loans & Returns", "Please select a loan first.")
        return

    if _is_admin(main_win):
        if loan["state"] != "return":
            QMessageBox.information(
                main_win,
                "Loans & Returns",
                f"{loan['borrower_name']} has not requested a return for this loan yet.",
            )
            return
        open_review = getattr(main_win, "open_return_review", None)
        if open_review is not None:
            open_review(loan["loan_id"])  # verification happens there
        return

    user_id = str(_user(main_win).get("user_id", ""))
    try:
        result = request_return(loan["loan_id"], user_id, db_path=_db(main_win))
    except (ValueError, PermissionError) as exc:
        QMessageBox.warning(main_win, "Loans & Returns", str(exc))
        return

    try:  # best effort: the return request itself is already saved
        item = main_win.items_by_id.get(loan["item_id"])
        name = str(_attr(item, "name", loan["item_id"])) if item else loan["item_id"]
        notify_admins(
            "Return requested",
            f"{loan['borrower_name']} wants to return {loan['quantity']} x {name}. "
            f"Loan ID: {loan['loan_id']}. Open Returns Review to verify it.",
            db_path=_db(main_win),
        )
    except Exception:
        pass

    on_loans_changed(main_win, loan["item_id"])
    refresh_notes = getattr(main_win, "refresh_notifications", None)
    if refresh_notes is not None:
        refresh_notes()
    QMessageBox.information(main_win, "Loans & Returns", result["message"])


def open_overdue_dialog(main_win, overdue_ui_path: Path) -> None:
    service = OverdueAlertService(_db(main_win))
    admin = _is_admin(main_win)
    uid = _user(main_win).get("user_id")

    def fetch_overdue():
        loans = service.get_overdue_loans()  # DB query + OverdueMinHeap ordering
        return loans if admin else [loan for loan in loans if loan.borrower_id == uid]

    OverdueAlertDialog(
        overdue_ui_path,
        loans=fetch_overdue(),
        on_refresh=fetch_overdue,
        parent=main_win,
    ).exec()


# ----------------------------------------------------------------- setup
def setup_loans_tab(main_win, overdue_ui_path: Path) -> None:
    """Connect every widget on loan_tab. Call once after the user has logged in."""
    admin = _is_admin(main_win)

    return_btn = _w(main_win, QPushButton, "pushButton_5")
    if return_btn is not None:
        return_btn.setText("Review Return" if admin else "Request Return")
        return_btn.clicked.connect(lambda: on_return_clicked(main_win))

    # The admin grades the equipment in the Returns Review tab, and the services
    # stamp the real return time, so these two controls are informational only.
    date_edit = _w(main_win, QDateEdit, "return_date_edit")
    if date_edit is not None:
        date_edit.setDate(QDate.currentDate())
        date_edit.setEnabled(False)
    condition_combo = _w(main_win, QComboBox, "return_condition_combo")
    if condition_combo is not None:
        condition_combo.setEnabled(False)

    table = _w(main_win, QTableWidget, "active_loans_table_2")
    if table is not None:
        table.itemSelectionChanged.connect(lambda: on_loan_selection_changed(main_win))

    overdue_btn = _w(main_win, QPushButton, "pushButton_2")
    if overdue_btn is not None:
        overdue_btn.clicked.connect(lambda: open_overdue_dialog(main_win, overdue_ui_path))

    # Hooks the other controllers already look for.
    main_win.on_borrow_synced = lambda result: on_loans_changed(
        main_win, (result or {}).get("item_id")
    )
    main_win.refresh_ui_views = lambda: on_loans_changed(main_win)

    on_loans_changed(main_win)
