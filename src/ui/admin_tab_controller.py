"""Admin's Panel tab: connects admin_tab widgets to services and the DSAs.

Add item   -> services.add_item.add_item (validation + AVL insert), then SQLite,
              HashTable (items_by_id) and the search Trie/HashTable.
CSV / PDF  -> services.report_service (merge_sort based exports).
Backup     -> services.backup_service.create_backup (database + pictures in a .zip).
Restore    -> services.backup_service.restore_backup, then reloads every DSA.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFileDialog,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QWidget,
)

from src.db.db_manager import DB_PATH, execute, fetch_all, fetch_one, init_db, record_audit
from src.dsa.trie import Trie
from src.models.entities import Item, Loan
from src.services.add_item import add_item
from src.services.backup_service import create_backup, restore_backup
from src.services.image_service import delete_equipment_image
from src.services.item_loader import load_items_into_dsas
from src.services.report_service import (
    export_inventory_csv,
    export_inventory_pdf,
    export_loans_csv,
    export_returns_csv,
)
from src.services.return_verification import get_returns
from src.services.search_service import InventorySearch
from src.ui.loans_tab_controller import on_loans_changed

# The Designer combo says "Diagnostic & Testing" but the catalog and the Browse
# filter use "Diagnostic & Testing Tools". Normalise so new items are filterable.
CATEGORY_ALIASES = {"diagnostic & testing": "Diagnostic & Testing Tools"}


# ----------------------------------------------------------------- helpers
def _w(main_win, widget_type, name: str):
    return main_win.findChild(widget_type, name)


def _db(main_win):
    return getattr(main_win, "db_path", DB_PATH)


def _app_dir(main_win) -> Path:
    """Folder that holds inventory.db, images/, thumbnails/ and backups/."""
    return Path(_db(main_win)).parent


def _user_id(main_win) -> str:
    return str((getattr(main_win, "current_user", None) or {}).get("user_id", ""))


def _require_admin(main_win) -> bool:
    """Check the database, not just the in-memory session, before any admin action."""
    row = fetch_one(
        "SELECT user_id FROM users WHERE user_id = ? AND role = 'admin' AND is_active = 1",
        (_user_id(main_win),),
        db_path=_db(main_win),
    )
    if row is None:
        QMessageBox.warning(main_win, "Admin's Panel", "Administrator access is required.")
        return False
    return True


def _canonical_category(text: str) -> str:
    cleaned = " ".join(text.split())
    return CATEGORY_ALIASES.get(cleaned.lower(), cleaned)


def _refresh_browse(main_win) -> None:
    if getattr(main_win, "search_service", None) is not None:
        from src.ui.browse_tab_controller import refresh_browse_results

        refresh_browse_results(main_win)


# ---------------------------------------------------------------- add item
def on_choose_image(main_win) -> None:
    path, _ = QFileDialog.getOpenFileName(
        main_win, "Choose equipment image", "", "Images (*.png *.jpg *.jpeg)"
    )
    if not path:
        return
    main_win._admin_image_path = path
    label = _w(main_win, QLabel, "selected_image_label")
    if label is not None:
        label.setText(Path(path).name)


def _clear_add_form(main_win) -> None:
    for name in (
        "admin_name_input", "admin_manufacturer_input", "admin_model_input",
        "admin_serial_input", "admin_location_input",
    ):
        edit = _w(main_win, QLineEdit, name)
        if edit is not None:
            edit.clear()
    spin = _w(main_win, QSpinBox, "admin_quantity_spin")
    if spin is not None:
        spin.setValue(1)
    for name in ("admin_category_input", "admin_condition_combo"):
        combo = _w(main_win, QComboBox, name)
        if combo is not None:
            combo.setCurrentIndex(0 if name == "admin_condition_combo" else -1)
    acquired = _w(main_win, QDateEdit, "admin_date_acquired_edit")
    if acquired is not None:
        acquired.setDate(QDate.currentDate())
    main_win._admin_image_path = None
    label = _w(main_win, QLabel, "selected_image_label")
    if label is not None:
        label.setText("No image selected")


def _rebuild_avl(main_win) -> None:
    avl = main_win.items_avl
    avl.root = None
    for item in main_win.items_list:
        avl.insert(item, key=item.name.lower())


def on_add_item_clicked(main_win) -> None:
    if not _require_admin(main_win):
        return

    def text(name: str) -> str:
        edit = _w(main_win, QLineEdit, name)
        return edit.text() if edit is not None else ""

    category_combo = _w(main_win, QComboBox, "admin_category_input")
    condition_combo = _w(main_win, QComboBox, "admin_condition_combo")
    quantity_spin = _w(main_win, QSpinBox, "admin_quantity_spin")
    acquired_edit = _w(main_win, QDateEdit, "admin_date_acquired_edit")

    category = _canonical_category(category_combo.currentText() if category_combo else "")
    condition = condition_combo.currentText() if condition_combo else "Good"
    quantity = quantity_spin.value() if quantity_spin else 1
    acquired = acquired_edit.date().toString("yyyy-MM-dd") if acquired_edit else date.today().isoformat()
    image_path = getattr(main_win, "_admin_image_path", None)
    admin_id = _user_id(main_win)

    created: dict = {}
    items_before = len(main_win.items_list)

    def persist(item: Item) -> None:
        """Runs inside add_item() after the AVL insert. Raising here is handled below."""
        created["item"] = item
        now = datetime.now(timezone.utc).isoformat()
        item.created_at = f"{acquired}T00:00:00+00:00"
        item.updated_at = now
        if item.condition != "Good":
            item.quantity_available = 0  # same rule as seed_items.py

        execute(
            """
            INSERT INTO items (
                item_id, name, category, manufacturer, model, serial_no,
                quantity_total, quantity_available, location, condition,
                image_path, thumbnail_path, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item.item_id, item.name, item.category, item.manufacturer,
                item.model, item.serial_no, item.quantity_total,
                item.quantity_available, item.location, item.condition,
                item.image_path, item.thumbnail_path, item.created_at, item.updated_at,
            ),
            db_path=_db(main_win),
        )

        main_win.items_by_id.insert(item.item_id, item)
        main_win.search_service.add_item(item)  # id_table + trie + cache invalidation
        trie = getattr(main_win, "name_trie", None)
        if trie is not None and trie is not main_win.search_service.name_trie:
            trie.insert(item.name, item.item_id)

        record_audit(
            actor=admin_id,
            action="add_item",
            details=f"Added {item.quantity_total} x {item.name} ({item.item_id}).",
            db_path=_db(main_win),
        )

    try:
        item = add_item(
            main_win.items_avl,
            main_win.items_list,
            name=text("admin_name_input"),
            category=category,
            manufacturer=text("admin_manufacturer_input"),
            model=text("admin_model_input"),
            serial=text("admin_serial_input"),
            quantity=quantity,
            location=text("admin_location_input"),
            condition=condition,
            image_path=image_path,
            on_item_added=persist,
        )
    except Exception as exc:
        # add_item may already have appended to items_list / the AVL tree.
        if len(main_win.items_list) > items_before:
            del main_win.items_list[items_before:]
            _rebuild_avl(main_win)
        if "item" in created:
            delete_equipment_image(created["item"].image_path)
        if isinstance(exc, (ValueError, sqlite3.Error)):
            QMessageBox.warning(main_win, "Add Item", str(exc))
            return
        raise

    _clear_add_form(main_win)
    _refresh_browse(main_win)
    QMessageBox.information(
        main_win, "Add Item", f"{item.name} was added as {item.item_id}."
    )


# ----------------------------------------------------------------- reports
def _load_all_loans(main_win) -> list[Loan]:
    rows = fetch_all(
        """
        SELECT loan_id, item_id, borrower_id, borrower_name, quantity,
               borrowed_at, due_at, reasons_borrowed, role, state,
               returned_at, status
        FROM loans
        """,
        db_path=_db(main_win),
    )
    return [Loan(**row) for row in rows]


def on_export_csv(main_win) -> None:
    if not _require_admin(main_win):
        return
    choice, ok = QInputDialog.getItem(
        main_win, "Export CSV", "What do you want to export?",
        ["Inventory", "Loans", "Returns (what was received)"], 0, False,
    )
    if not ok:
        return
    kind = choice.split()[0].lower()  # inventory / loans / returns
    default = Path.home() / f"{kind}_{date.today():%Y%m%d}.csv"
    path, _ = QFileDialog.getSaveFileName(
        main_win, "Export CSV", str(default), "CSV files (*.csv)"
    )
    if not path:
        return
    try:
        if choice == "Inventory":
            export_inventory_csv(main_win.items_list, path)
        elif choice == "Loans":
            export_loans_csv(_load_all_loans(main_win), path)
        else:
            export_returns_csv(get_returns(_db(main_win)), path)
    except (OSError, sqlite3.Error) as exc:  # e.g. the file is open in Excel
        QMessageBox.warning(main_win, "Export CSV", f"Could not write the file:\n{exc}")
        return
    record_audit(_user_id(main_win), "export_csv", f"Exported {choice} to {path}.", db_path=_db(main_win))
    QMessageBox.information(main_win, "Export CSV", f"Saved to {path}")


def on_export_pdf(main_win) -> None:
    if not _require_admin(main_win):
        return
    default = Path.home() / f"inventory_{date.today():%Y%m%d}.pdf"
    path, _ = QFileDialog.getSaveFileName(
        main_win, "Export PDF", str(default), "PDF files (*.pdf)"
    )
    if not path:
        return
    try:
        export_inventory_pdf(main_win.items_list, path)
    except OSError as exc:
        QMessageBox.warning(main_win, "Export PDF", f"Could not write the file:\n{exc}")
        return
    record_audit(_user_id(main_win), "export_pdf", f"Exported inventory PDF to {path}.", db_path=_db(main_win))
    QMessageBox.information(main_win, "Export PDF", f"Saved to {path}")


# --------------------------------------------------------- backup / restore
def reload_all_dsas(main_win) -> None:
    """Rebuild items list, AVL, hash table, trie, search index, loans and waitlists."""
    load_items_into_dsas(
        main_win.items_list,
        main_win.items_avl,
        getattr(main_win, "name_trie", None) or Trie(),
        main_win.items_by_id,
        db_path=_db(main_win),
    )
    main_win.search_service = InventorySearch(main_win.items_avl, main_win.items_list)
    on_loans_changed(main_win)  # loans, heap, waitlist queues, tables, browse refresh


def on_backup(main_win) -> None:
    if not _require_admin(main_win):
        return
    app_dir = _app_dir(main_win)
    folder = QFileDialog.getExistingDirectory(
        main_win, "Choose where to save the backup", str(app_dir / "backups")
    )
    if not folder:
        return
    try:
        result = create_backup(_user_id(main_win), app_dir=app_dir, destination_dir=folder)
    except (OSError, sqlite3.Error, PermissionError, ValueError, RuntimeError) as exc:
        QMessageBox.warning(main_win, "Backup Data", f"Backup failed:\n{exc}")
        return
    QMessageBox.information(
        main_win,
        "Backup Data",
        f"{result['message']}\n\n{result['path']}\n"
        f"{result['images_included']} picture(s) included.",
    )


def on_restore(main_win) -> None:
    if not _require_admin(main_win):
        return
    app_dir = _app_dir(main_win)
    path, _ = QFileDialog.getOpenFileName(
        main_win, "Restore Backup Data", str(app_dir / "backups"), "Backup bundle (*.zip)"
    )
    if not path:
        return
    answer = QMessageBox.warning(
        main_win,
        "Restore Backup Data",
        "This replaces ALL current data (items, loans, waitlists, users and pictures) "
        "with the backup. A safety backup of the current data is saved first.\n\nContinue?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    if answer != QMessageBox.StandardButton.Yes:
        return

    try:
        result = restore_backup(path, _user_id(main_win), app_dir=app_dir)
        init_db(_db(main_win))  # make sure every table and index exists
    except (OSError, sqlite3.Error, PermissionError, ValueError, RuntimeError) as exc:
        QMessageBox.warning(main_win, "Restore Backup Data", f"Restore failed:\n{exc}")
        return

    reload_all_dsas(main_win)

    still_admin = fetch_one(
        "SELECT user_id FROM users WHERE user_id = ? AND role = 'admin' AND is_active = 1",
        (_user_id(main_win),),
        db_path=_db(main_win),
    )
    note = ""
    if still_admin is None:
        note = "\n\nYour account is not an active administrator in this backup. Please restart and log in again."
    QMessageBox.information(
        main_win,
        "Restore Backup Data",
        f"Backup restored ({result['images_restored']} picture(s)).\n"
        f"Previous data saved to:\n{result['safety_backup']}{note}",
    )


# ------------------------------------------------------------------- setup
def setup_admin_tab(main_win) -> None:
    """Connect every widget on admin_tab. Call once after the user has logged in."""
    tabs = _w(main_win, QTabWidget, "overdue_tab")  # the QTabWidget's object name in the .ui
    admin_page = _w(main_win, QWidget, "admin_tab")
    is_admin = (getattr(main_win, "current_user", None) or {}).get("role") == "admin"

    if tabs is not None and admin_page is not None and not is_admin:
        tabs.setTabVisible(tabs.indexOf(admin_page), False)
        return  # nothing to wire for students and faculty

    main_win._admin_image_path = None

    wiring = {
        "choose_image_btn": on_choose_image,
        "add_item_btn": on_add_item_clicked,
        "export_csv_btn": on_export_csv,
        "export_pdf_btn": on_export_pdf,
        "backup_btn": on_backup,
        "restore_btn": on_restore,
    }
    for name, handler in wiring.items():
        button = _w(main_win, QPushButton, name)
        if button is not None:
            button.clicked.connect(lambda _checked=False, h=handler: h(main_win))

    category_combo = _w(main_win, QComboBox, "admin_category_input")
    if category_combo is not None:
        category_combo.setCurrentIndex(-1)  # show the "Category" placeholder
    acquired = _w(main_win, QDateEdit, "admin_date_acquired_edit")
    if acquired is not None:
        acquired.setDate(QDate.currentDate())
        acquired.setMaximumDate(QDate.currentDate())
