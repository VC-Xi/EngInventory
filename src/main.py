import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from PySide6.QtCore import QFile
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from src.db.db_manager import DB_PATH, init_db
from src.dsa.avl_tree import AVLTree
from src.dsa.hash_table import HashTable
from src.dsa.linked_list import ActiveLoansLinkedList
from src.dsa.min_heap import OverdueMinHeap
from src.dsa.stack import Stack
from src.dsa.trie import Trie
from src.services.item_loader import load_items_into_dsas
from src.services.seed_items import seed_default_items
from src.ui.admin_tab_controller import setup_admin_tab
from src.ui.browse_tab_controller import setup_browse_tab
from src.ui.loans_tab_controller import setup_loans_tab
from src.ui.first_run_admin_dialog import run_first_time_setup
from src.ui.login_signup_dialog import LoginDialog
from src.ui.menu_controller import setup_menu_bar
from src.ui.notifications_tab_controller import setup_notifications_tab
from src.ui.returns_review_controller import setup_returns_review_tab
from src.ui.theme import apply_theme
from src.ui.users_tab_controller import setup_users_tab

# Paths are relative to this file, so they work on any machine.
# When packaged with PyInstaller, bundled files are unpacked to sys._MEIPASS.
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys._MEIPASS)
else:
    BASE_DIR = Path(__file__).resolve().parent
UI_DIR = BASE_DIR / "ui"
# Next to seed_images: <project>/assets in development, <bundle>/assets when frozen.
ASSETS_DIR = (BASE_DIR if getattr(sys, "frozen", False) else BASE_DIR.parent) / "assets"
LOGO_PATH = ASSETS_DIR / "eac_logo.png"

LOGIN_UI_PATH = UI_DIR / "login_dialog.ui"
MAIN_UI_PATH = UI_DIR / "pySide6_designer.ui"
BORROW_FORM_UI_PATH = UI_DIR / "borrow_form.ui"
OVERDUE_UI_PATH = UI_DIR / "overdue_alerts_design.ui"


def load_ui_widget(ui_path: Path):
    """Load a .ui file, with a clear error if it is missing, empty or malformed."""
    ui_path = Path(ui_path)
    if not ui_path.is_file():
        raise FileNotFoundError(f"UI file not found: {ui_path}")
    if ui_path.stat().st_size == 0:
        raise RuntimeError(f"UI file is empty: {ui_path}")

    try:
        ET.parse(ui_path)
    except ET.ParseError as exc:
        raise RuntimeError(f"{ui_path.name} is not valid XML ({exc}). Re-save it from Qt Designer.") from exc

    ui_file = QFile(str(ui_path))
    if not ui_file.open(QFile.OpenModeFlag.ReadOnly):
        raise RuntimeError(f"Could not open {ui_path}: {ui_file.errorString()}")
    try:
        loader = QUiLoader()
        widget = loader.load(ui_file)
        loader_error = loader.errorString()
    finally:
        ui_file.close()

    if widget is None:
        raise RuntimeError(f"Qt could not load {ui_path.name}: {loader_error or 'unknown error'}")
    return widget


def main() -> int:
    app = QApplication(sys.argv)

    init_db(DB_PATH)
    seed_default_items(DB_PATH)

    # Fresh install: nobody can log in as admin yet, so ask for the first admin account.
    if not run_first_time_setup(DB_PATH):
        return 0

    login_dialog = LoginDialog(ui_path=LOGIN_UI_PATH, db_path=DB_PATH)
    if login_dialog.exec() != QDialog.DialogCode.Accepted or login_dialog.authenticated_user is None:
        return 0

    current_user = login_dialog.authenticated_user

    try:
        main_win = load_ui_widget(MAIN_UI_PATH)
    except (FileNotFoundError, RuntimeError) as exc:
        QMessageBox.critical(None, "EngInventory", f"The main window could not be loaded.\n\n{exc}")
        return 1

    main_win.current_user = current_user
    main_win.current_user_id = (
        current_user.get("user_id", "")
        if isinstance(current_user, dict)
        else getattr(current_user, "user_id", "")
    )
    main_win.db_path = DB_PATH

    main_win.items_by_id = HashTable()
    main_win.items_avl = AVLTree()
    main_win.name_trie = Trie()
    main_win.waitlist_queues = {}
    main_win.undo_stack = Stack()
    main_win.overdue_heap = OverdueMinHeap()
    main_win.active_loans_ll = ActiveLoansLinkedList()
    main_win.items_list = []
    main_win.loans_list = []

    load_items_into_dsas(
        items_list=main_win.items_list,
        items_avl=main_win.items_avl,
        name_trie=main_win.name_trie,
        items_by_id=main_win.items_by_id,
        db_path=main_win.db_path,
    )

    setup_browse_tab(main_win, BORROW_FORM_UI_PATH)
    setup_loans_tab(main_win, OVERDUE_UI_PATH)
    setup_admin_tab(main_win)
    setup_returns_review_tab(main_win)  # admin only: verify returned equipment, undo
    setup_users_tab(main_win)  # admin only: add users / admins, activate, change role
    setup_notifications_tab(main_win)
    setup_menu_bar(main_win)  # last, so it can list every tab
    apply_theme(main_win, LOGO_PATH)  # colours, window icon, logo in the menu bar

    main_win.setWindowTitle(
        f"EngInventory - {current_user['username']} ({current_user['role']})"
    )
    main_win.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
