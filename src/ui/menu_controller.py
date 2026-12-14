"""Menu bar: replaces the placeholder File > Open / Save with real actions.

File   Export inventory / loans / returns (CSV), Export PDF, Backup, Restore, Exit
Edit   Undo last return (Ctrl+Z), Refresh (F5)
Go     one entry per tab (Ctrl+1 ... Ctrl+5), Overdue alerts (Ctrl+D)
Help   Keyboard shortcuts, About

Most actions simply click the matching button, so the menu and the buttons can
never disagree and there is no duplicated logic. Admin-only actions are only
added for admins.
"""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QMenuBar, QMessageBox, QPushButton, QTabWidget

APP_NAME = "EngInventory"
APP_VERSION = "1.0"

SHORTCUTS = (
    ("Ctrl+Z", "Undo the last verified return (admin)"),
    ("F5", "Refresh loans, stock and notifications"),
    ("Ctrl+D", "Show overdue alerts"),
    ("Ctrl+1 ... Ctrl+5", "Switch between the tabs"),
    ("Ctrl+B", "Back up the database and pictures (admin)"),
    ("Ctrl+Q", "Exit"),
)


def _is_admin(main_win) -> bool:
    return (getattr(main_win, "current_user", None) or {}).get("role") == "admin"


def _add(
    main_win,
    menu,
    text: str,
    slot: Callable[[], None],
    shortcut: Optional[str] = None,
    tip: str = "",
) -> QAction:
    action = QAction(text, main_win)
    if shortcut:
        action.setShortcut(QKeySequence(shortcut))
    if tip:
        action.setStatusTip(tip)
    action.triggered.connect(lambda _checked=False: slot())
    menu.addAction(action)
    return action


def _click(main_win, button_name: str) -> Callable[[], None]:
    """Slot that presses an existing button (keeps one code path per feature)."""

    def run() -> None:
        button = main_win.findChild(QPushButton, button_name)
        if button is not None and button.isEnabled():
            button.click()

    return run


def _refresh(main_win) -> None:
    refresh = getattr(main_win, "refresh_ui_views", None)
    if refresh is not None:
        refresh()
    notif = getattr(main_win, "refresh_notifications", None)
    if notif is not None:
        notif()
    main_win.statusBar().showMessage("Refreshed.", 3000)


def _about(main_win) -> None:
    QMessageBox.about(
        main_win,
        f"About {APP_NAME}",
        f"<b>{APP_NAME}</b> {APP_VERSION}<br>"
        "School of Engineering equipment and tools inventory.<br><br>"
        "Runs fully offline. Data is stored in your Windows user profile, "
        "so it is kept when the program is updated.<br>"
        "Built with Python, PySide6 and SQLite.",
    )


def _shortcuts(main_win) -> None:
    rows = "".join(f"<tr><td><b>{keys}</b>&nbsp;&nbsp;</td><td>{what}</td></tr>" for keys, what in SHORTCUTS)
    QMessageBox.information(main_win, "Keyboard shortcuts", f"<table>{rows}</table>")


def setup_menu_bar(main_win) -> None:
    """Rebuild the menu bar. Call last in main(), after every tab is set up."""
    menubar = main_win.findChild(QMenuBar, "menubar") or main_win.menuBar()
    menubar.clear()  # removes the placeholder Open / Save / About actions
    admin = _is_admin(main_win)

    # ---- File
    file_menu = menubar.addMenu("&File")
    if admin:
        _add(main_win, file_menu, "Export &CSV...", _click(main_win, "export_csv_btn"),
             tip="Inventory, loans or returns history")
        _add(main_win, file_menu, "Export &PDF...", _click(main_win, "export_pdf_btn"))
        file_menu.addSeparator()
        _add(main_win, file_menu, "&Back up data...", _click(main_win, "backup_btn"), "Ctrl+B",
             "Zip the database and pictures")
        _add(main_win, file_menu, "&Restore from backup...", _click(main_win, "restore_btn"),
             tip="Replace all data with a backup file")
        file_menu.addSeparator()
    _add(main_win, file_menu, "E&xit", main_win.close, "Ctrl+Q")

    # ---- Edit
    edit_menu = menubar.addMenu("&Edit")
    if admin:
        undo = _add(main_win, edit_menu, "&Undo last return", lambda: main_win.undo_last_return(),
                    "Ctrl+Z", "Reverse the most recent verified return")
        undo.setEnabled(hasattr(main_win, "undo_last_return"))
    _add(main_win, edit_menu, "&Refresh", lambda: _refresh(main_win), "F5")

    # ---- Go
    go_menu = menubar.addMenu("&Go")
    tabs = main_win.findChild(QTabWidget, "overdue_tab")
    if tabs is not None:
        number = 0
        for i in range(tabs.count()):
            if not tabs.isTabVisible(i):  # e.g. Admin's Panel is hidden for borrowers
                continue
            number += 1
            widget = tabs.widget(i)
            label = tabs.tabText(i).split(" (")[0]  # drop live counters like "(2)"
            shortcut = f"Ctrl+{number}" if number <= 9 else None
            _add(main_win, go_menu, label, lambda w=widget: tabs.setCurrentWidget(w), shortcut)
    go_menu.addSeparator()
    _add(main_win, go_menu, "&Overdue alerts", _click(main_win, "pushButton_2"), "Ctrl+D",
         "Overdue loans, most overdue first")

    # ---- Help
    help_menu = menubar.addMenu("&Help")
    _add(main_win, help_menu, "&Keyboard shortcuts", lambda: _shortcuts(main_win))
    _add(main_win, help_menu, f"&About {APP_NAME}", lambda: _about(main_win))
