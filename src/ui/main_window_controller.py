from pathlib import Path
from PySide6.QtWidgets import QMessageBox, QPushButton, QTableWidget

from src.dsa.hash_table import HashTable
from src.dsa.linked_list import ActiveLoansLinkedList
from src.dsa.min_heap import OverdueMinHeap
from src.dsa.queue import Queue
from src.ui.borrow_dialog import BorrowDialog


def get_selected_item_id(main_win) -> str | None:
    """Return the currently selected Item ID from `tableWidget` (column 0)."""
    table = main_win.findChild(QTableWidget, "tableWidget")
    if table is None:
        return None
    row = table.currentRow()
    if row < 0:
        return None
    id_cell = table.item(row, 0)
    if id_cell is None:
        return None
    item_id = id_cell.text().strip()
    return item_id or None


def refresh_browse_row_and_details(main_win, item_id: str | None = None) -> None:
    """Update `tableWidget` row values and detail labels from `items_by_id` (D1)."""
    table = main_win.findChild(QTableWidget, "tableWidget")
    if table is None:
        return

    target_id = item_id or get_selected_item_id(main_win)
    if not target_id:
        return

    item = main_win.items_by_id.get(target_id)
    if item is None:
        return

    if isinstance(item, dict):
        name = item.get("name", "")
        category = item.get("category", "")
        avail = int(item.get("quantity_available", 0))
        total = int(item.get("quantity_total", avail))
        cond = item.get("condition", "")
        loc = item.get("location", "")
    else:
        name = getattr(item, "name", "")
        category = getattr(item, "category", "")
        avail = int(getattr(item, "quantity_available", 0))
        total = int(getattr(item, "quantity_total", avail))
        cond = getattr(item, "condition", "")
        loc = getattr(item, "location", "")

    for row in range(table.rowCount()):
        cell = table.item(row, 0)
        if cell and cell.text().strip() == target_id:
            if table.item(row, 3):
                table.item(row, 3).setText(str(avail))
            if table.item(row, 4) and cond:
                table.item(row, 4).setText(str(cond))
            break

    if getattr(main_win, "detail_name_label", None):
        main_win.detail_name_label.setText(str(name) or target_id)
    if getattr(main_win, "detail_specs_label", None):
        main_win.detail_specs_label.setText(
            f"ID: {target_id} | Category: {category} | Location: {loc}"
        )
    if getattr(main_win, "detail_status_label", None):
        main_win.detail_status_label.setText(
            f"Available: {avail} / {total} ({cond})"
        )


def on_borrow_completed(main_win, result: dict) -> None:
    """Sync SQLite borrow/waitlist result into in-memory DSAs and UI."""
    status = result.get("status")
    item_id = result.get("item_id")
    qty = int(result.get("quantity", 0))

    items_by_id: HashTable = main_win.items_by_id
    waitlist_queues: dict[str, Queue] = main_win.waitlist_queues
    active_loans_ll: ActiveLoansLinkedList = main_win.active_loans_ll
    overdue_heap: OverdueMinHeap = main_win.overdue_heap

    if status == "borrowed":
        item = items_by_id.get(item_id)
        if item is not None:
            if isinstance(item, dict):
                item["quantity_available"] = max(
                    0, int(item.get("quantity_available", 0)) - qty
                )
            else:
                item.quantity_available = max(
                    0, int(item.quantity_available) - qty
                )
            items_by_id.insert(item_id, item)

        loan_record = {
            "loan_id": result["loan_id"],
            "item_id": item_id,
            "item_name": result.get("item_name", ""),
            "borrower_id": main_win.current_user.get("user_id", ""),
            "borrower_name": main_win.current_user.get("username", ""),
            "role": main_win.current_user.get("role", ""),
            "quantity": qty,
            "due_at": result.get("due_at"),
            "state": "borrow",
            "status": "active",
        }
        active_loans_ll.insert(loan_record)
        overdue_heap.insert(loan_record)
        main_win.loans_list.append(loan_record)

    elif status == "waiting":
        if item_id not in waitlist_queues:
            waitlist_queues[item_id] = Queue()
        waitlist_queues[item_id].enqueue(result)

    refresh_browse_row_and_details(main_win, item_id)
    if hasattr(main_win, "refresh_ui_views") and callable(main_win.refresh_ui_views):
        main_win.refresh_ui_views()


def open_borrow_dialog_for_selected(main_win, borrow_form_ui_path: Path) -> None:
    """Open `BorrowDialog` for the currently selected item row."""
    item_id = get_selected_item_id(main_win)
    if not item_id:
        QMessageBox.warning(
            main_win,
            "Borrow Equipment",
            "Please select a row in the equipment table first.",
        )
        return

    item = main_win.items_by_id.get(item_id)
    if item is None:
        QMessageBox.warning(
            main_win,
            "Borrow Equipment",
            f"Item '{item_id}' was not found in inventory.",
        )
        return

    if isinstance(item, dict):
        item_name = item.get("name", "")
        available_qty = int(item.get("quantity_available", 0))
        total_qty = int(item.get("quantity_total", available_qty))
    else:
        item_name = getattr(item, "name", "")
        available_qty = int(getattr(item, "quantity_available", 0))
        total_qty = int(getattr(item, "quantity_total", available_qty))

    queue = main_win.waitlist_queues.get(item_id)
    waitlist_count = len(queue.items) if queue is not None else 0

    dialog = BorrowDialog(
        ui_path=borrow_form_ui_path,
        item_id=item_id,
        item_name=item_name,
        available_qty=available_qty,
        max_total_qty=total_qty,
        waitlist_count=waitlist_count,
        default_borrower_id=str(main_win.current_user.get("user_id", "")),
        db_path=main_win.db_path,
        on_borrow_completed=lambda res: on_borrow_completed(main_win, res),
        parent=main_win,
    )
    dialog.exec()


    browse_table = main_win.findChild(QTableWidget, "tableWidget")
    if browse_table is not None:
        browse_table.itemSelectionChanged.connect(
            lambda: refresh_browse_row_and_details(main_win)
        )