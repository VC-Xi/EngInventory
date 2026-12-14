from pathlib import Path
from typing import Optional
from src.db.db_manager import DB_PATH

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from src.dsa.avl_tree import AVLTree
from src.models.entities import Item
from src.services.image_service import get_image_paths
from src.services.search_service import InventorySearch, SORT_BY_CATEGORY, SORT_BY_NAME
from src.ui.borrow_dialog import BorrowDialog
from typing import Any


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).strip().split())


def _normalize_category_filter(value: Optional[str]) -> Optional[str]:
    cleaned = _clean_text(value)
    if not cleaned or cleaned.lower() == "all categories":
        return None
    return cleaned.lower()


def _get_selected_category(category_combo: Any, main_win: Any) -> Optional[str]:
    raw_text = category_combo.currentText() if category_combo is not None else ""
    selected_category = _normalize_category_filter(raw_text)
    print(
        "[DEBUG category filter]",
        "raw_combo=", repr(raw_text),
        "normalized=", repr(selected_category),
        "item_categories=", [repr(getattr(it, "category", None)) for it in getattr(main_win, "items_list", [])],
    )
    return selected_category

def _item_attr(item: Item | dict, field: str, default=None):
    if isinstance(item, dict):
        return item.get(field, default)
    return getattr(item, field, default)


def build_inventory_search(
    items: list[Item],
    avl_tree: Optional[AVLTree] = None,
    *,
    already_in_tree: bool = False,
) -> InventorySearch:
    if avl_tree is None:
        tree = AVLTree(key_func=lambda it: _item_attr(it, "name", "").lower())
        for item in items:
            tree.insert(item, key=_item_attr(item, "name", "").lower())
        return InventorySearch(avl_tree=tree, items=items)

    if not already_in_tree:
        for item in items:
            avl_tree.insert(item, key=_item_attr(item, "name", "").lower())

    return InventorySearch(avl_tree=avl_tree, items=items)


def _selected_category(combo: Optional[QComboBox]) -> Optional[str]:
    if combo is None:
        return None
    text = combo.currentText().strip()
    if not text or text.lower() == "all categories":
        return None
    return text


def populate_browse_table(main_win, items: list[Item]) -> None:
    table = main_win.findChild(QTableWidget, "tableWidget")
    if table is None:
        return

    table.setRowCount(len(items))
    for row_idx, item in enumerate(items):
        values = [
            str(_item_attr(item, "item_id", "")),
            str(_item_attr(item, "name", "")),
            str(_item_attr(item, "category", "")),
            str(_item_attr(item, "quantity_available", 0)),
            str(_item_attr(item, "condition", "")),
            str(_item_attr(item, "location", "")),
        ]
        for col_idx, val in enumerate(values):
            cell = table.item(row_idx, col_idx)
            if cell is None:
                cell = QTableWidgetItem(val)
                table.setItem(row_idx, col_idx, cell)
            else:
                cell.setText(val)

    if items and table.currentRow() < 0:
        table.selectRow(0)
    elif not items:
        update_browse_detail_panel(main_win, None)


def update_browse_detail_panel(main_win, item: Optional[Item | dict]) -> None:
    name_label = main_win.findChild(QLabel, "detail_name_label")
    specs_label = main_win.findChild(QLabel, "detail_specs_label")
    status_label = main_win.findChild(QLabel, "detail_status_label")
    image_label = main_win.findChild(QLabel, "detail_image_label")

    if item is None:
        if name_label:
            name_label.setText("Item Name")
        if specs_label:
            specs_label.setText("Item Specs")
        if status_label:
            status_label.setText("Select Item to view availability")
        if image_label:
            image_label.setText("image")
        return

    item_id = str(_item_attr(item, "item_id", ""))
    name = str(_item_attr(item, "name", ""))
    category = str(_item_attr(item, "category", ""))
    manufacturer = str(_item_attr(item, "manufacturer", ""))
    model = str(_item_attr(item, "model", ""))
    serial_no = str(_item_attr(item, "serial_no", ""))
    avail = int(_item_attr(item, "quantity_available", 0))
    total = int(_item_attr(item, "quantity_total", avail))
    cond = str(_item_attr(item, "condition", ""))
    loc = str(_item_attr(item, "location", ""))
    image_filename = _item_attr(item, "image_path") or _item_attr(item, "thumbnail_path")

    if name_label:
        name_label.setText(name or item_id)
    if specs_label:
        specs_label.setText(
            f"ID: {item_id} | Category: {category}\n"
            f"Mfr/Model: {manufacturer} {model}\n"
            f"Serial: {serial_no} | Location: {loc}"
        )
    if status_label:
        status_label.setText(f"Available: {avail} / {total} | Condition: {cond}")

    if image_label:
        full_img, thumb_img = get_image_paths(image_filename)
        chosen_path = thumb_img if (thumb_img and thumb_img.is_file()) else full_img
        if chosen_path and chosen_path.is_file():
            pixmap = QPixmap(str(chosen_path))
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
        image_label.setText("No Image")


def refresh_browse_results(main_win) -> None:
    search_bar = main_win.findChild(QLineEdit, "search_bar")
    category_combo = main_win.findChild(QComboBox, "comboBox")

    query = search_bar.text() if search_bar is not None else ""
    category = _selected_category(category_combo)
    sort_by = SORT_BY_CATEGORY if category else SORT_BY_NAME

    search_svc: InventorySearch = main_win.search_service
    matches = search_svc.search(text=query, category=category, sort_by=sort_by)
    populate_browse_table(main_win, matches)


def on_browse_selection_changed(main_win) -> None:
    table = main_win.findChild(QTableWidget, "tableWidget")
    if table is None:
        return
    row = table.currentRow()
    if row < 0:
        update_browse_detail_panel(main_win, None)
        return
    id_cell = table.item(row, 0)
    if not id_cell:
        update_browse_detail_panel(main_win, None)
        return
    item_id = id_cell.text().strip()
    item = main_win.search_service.id_table.get(item_id)
    update_browse_detail_panel(main_win, item)


def open_borrow_for_browse_selection(main_win, borrow_form_ui_path: Path) -> None:
    table = main_win.findChild(QTableWidget, "tableWidget")
    row = table.currentRow() if table is not None else -1
    if table is None or row < 0 or not table.item(row, 0):
        QMessageBox.warning(main_win, "Borrow Equipment", "Please select an item first.")
        return

    item_id = table.item(row, 0).text().strip()
    item = main_win.search_service.id_table.get(item_id)
    if item is None:
        QMessageBox.warning(main_win, "Borrow Equipment", f"Item '{item_id}' not found.")
        return

    queue = main_win.waitlist_queues.get(item_id)
    waitlist_count = len(queue.items) if queue is not None else 0

    item_name = str(_item_attr(item, "name", ""))
    available_qty = int(_item_attr(item, "quantity_available", 0))
    total_qty_raw = _item_attr(item, "quantity_total", None)
    max_total_qty = int(total_qty_raw) if total_qty_raw is not None else None

    current_user_id = getattr(main_win, "current_user_id", "") or getattr(
        getattr(main_win, "current_user", None), "get", lambda *_: ""
    )("user_id", "")

    dialog = BorrowDialog(
        borrow_form_ui_path,
        item_id=item_id,
        item_name=item_name,
        available_qty=available_qty,
        max_total_qty=max_total_qty,
        waitlist_count=waitlist_count,
        default_borrower_id=current_user_id,
        db_path=getattr(main_win, "db_path", DB_PATH),
        on_borrow_completed=lambda res: on_browse_borrow_completed(main_win, res),
        parent=main_win,
    )
    dialog.exec()


def on_browse_borrow_completed(main_win, result: dict) -> None:
    # Stock is re-read from SQLite by on_borrow_synced, so don't subtract here.
    if hasattr(main_win, "on_borrow_synced") and callable(main_win.on_borrow_synced):
        main_win.on_borrow_synced(result)
    refresh_browse_results(main_win)

def setup_browse_tab(main_win, borrow_form_ui_path: Path) -> None:
    has_avl = getattr(main_win, "items_avl", None) is not None
    if not hasattr(main_win, "search_service") or main_win.search_service is None:
        main_win.search_service = build_inventory_search(
            getattr(main_win, "items_list", []),
            getattr(main_win, "items_avl", None),
            already_in_tree=has_avl,
        )

    search_bar = main_win.findChild(QLineEdit, "search_bar")
    if search_bar is not None:
        search_bar.textChanged.connect(lambda _text: refresh_browse_results(main_win))

    category_combo = main_win.findChild(QComboBox, "comboBox")
    if category_combo is not None:
        category_combo.currentTextChanged.connect(lambda _text: refresh_browse_results(main_win))

    table = main_win.findChild(QTableWidget, "tableWidget")
    if table is not None:
        table.itemSelectionChanged.connect(lambda: on_browse_selection_changed(main_win))

    borrow_btn = main_win.findChild(QPushButton, "borrow_btn")
    if borrow_btn is not None:
        borrow_btn.clicked.connect(
            lambda: open_borrow_for_browse_selection(main_win, borrow_form_ui_path)
        )

    def _normalize_category(value: Optional[str]) -> Optional[str]:
        if not value:
            return None
        cleaned = " ".join(value.strip().split())
        if not cleaned or cleaned.lower() == "all categories":
            return None
        return cleaned

    refresh_browse_results(main_win)
