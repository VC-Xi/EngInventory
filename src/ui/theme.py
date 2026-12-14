"""Look and feel: crimson accents (from the college crest) on the slate background.

apply_theme(main_win, logo_path) does three things
- appends a stylesheet on top of the one in pySide6_designer.ui (background gradient,
  menu bar and status bar colours stay exactly as designed in Qt Designer)
- sets the window / taskbar icon
- shows the logo at the left end of the menu bar

To change the colours, edit the constants below. Nothing here touches the database.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QLabel, QMenuBar

CRIMSON = "#d7182a"        # main accent (crest red)
CRIMSON_HOVER = "#e8303f"
CRIMSON_DARK = "#8f0022"   # pressed
CRIMSON_TINT = "#f6c9ce"   # selected table rows
SLATE = "#363f52"          # same as the menu bar
SLATE_DARK = "#242e42"
PANEL_ALT = "#f7f8fa"

STYLE = f"""
QPushButton {{
    background-color: {CRIMSON}; color: #ffffff; border: none;
    border-radius: 4px; padding: 5px 14px;
}}
QPushButton:hover {{ background-color: {CRIMSON_HOVER}; }}
QPushButton:pressed {{ background-color: {CRIMSON_DARK}; }}
QPushButton:disabled {{ background-color: #aab0bd; color: #eef0f4; }}

QTabBar::tab {{
    background: #d9dce4; color: {SLATE_DARK}; padding: 6px 14px; margin-right: 2px;
    border: 1px solid #b8bdc9; border-bottom: none;
    border-top-left-radius: 4px; border-top-right-radius: 4px;
}}
QTabBar::tab:hover:!selected {{ background: #eceef3; }}
QTabBar::tab:selected {{
    background: #ffffff; font-weight: bold; border-top: 3px solid {CRIMSON};
}}

QHeaderView::section {{
    background-color: {SLATE}; color: #ffffff; padding: 4px 6px;
    border: none; border-right: 1px solid #49546b;
}}
QTableWidget {{
    gridline-color: #e1e4ea; alternate-background-color: {PANEL_ALT};
    selection-background-color: {CRIMSON_TINT}; selection-color: {SLATE_DARK};
}}
QListWidget {{
    selection-background-color: {CRIMSON_TINT}; selection-color: {SLATE_DARK};
}}
QGroupBox {{ font-weight: bold; color: {SLATE_DARK}; }}

QMenuBar::item:selected {{ background-color: {CRIMSON}; }}
QMenu::item:selected {{ background-color: {CRIMSON}; }}
"""

LOGO_HEIGHT = 24  # px, fits the 30 px menu bar


def apply_theme(main_win, logo_path: Path | None = None) -> None:
    """Call last in main(), after the menu bar has been built."""
    main_win.setStyleSheet(main_win.styleSheet() + "\n" + STYLE)

    if logo_path is None or not Path(logo_path).is_file():
        return  # the app works fine without the logo file

    pixmap = QPixmap(str(logo_path))
    if pixmap.isNull():
        return

    main_win.setWindowIcon(QIcon(pixmap))

    menubar = main_win.findChild(QMenuBar, "menubar") or main_win.menuBar()
    label = QLabel(menubar)
    label.setPixmap(
        pixmap.scaledToHeight(LOGO_HEIGHT, Qt.TransformationMode.SmoothTransformation)
    )
    label.setStyleSheet("padding: 0; background: transparent;")  # menubar sheet adds padding
    label.setContentsMargins(8, 2, 6, 2)
    label.setToolTip("Emilio Aguinaldo College")
    menubar.setCornerWidget(label, Qt.Corner.TopLeftCorner)
    main_win.menu_logo = label  # keep a Python reference so Qt does not drop it
    label.show()
