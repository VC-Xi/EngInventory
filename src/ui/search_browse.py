import logging
import time
from typing import Any, List, Optional

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QFormLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QTableView, QVBoxLayout, QWidget,
)

from src.dsa.avl_tree import AVLTree
from src.dsa.hash_table import HashTable
from src.models.entities import Item
from src.services.image_service import get_image_paths
from src.services.search_service import (
    InventorySearch, SORT_BY_CATEGORY, SORT_BY_NAME,
)

logger = logging.getLogger(__name__)

ALL_CATEGORIES = "All Categories"
THUMB_SIZE = 56
DETAIL_IMAGE_SIZE = QSize(260, 190)
DETAIL_FIELDS = [
    "Item ID", "Name", "Category", "Manufacturer", "Model",
    "Serial No.", "Available", "Condition", "Location",
]


class InventoryTableModel(QAbstractTableModel):

    HEADERS = ["Image", "Name", "Category", "Available", "Condition", "Location"]

    def __init__(self) -> None:
        super().__init__()
        self.items: List[Item] = []
        # Our own hash table (D1) remembers loaded thumbnails: filename -> QPixmap.
        self.thumbnails = HashTable()

    def set_items(self, items: List[Item]) -> None:
        self.beginResetModel()
        self.items = items
        self.endResetModel()

    def item_at(self, row: int) -> Item:
        return self.items[row]

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.items)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section: int, orientation: Qt.Orientation,
                   role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if (role == Qt.ItemDataRole.DisplayRole
                and orientation == Qt.Orientation.Horizontal):
            return self.HEADERS[section]
        return None

    def data(self, index: QModelIndex,
             role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None

        item = self.items[index.row()]
        column = index.column()

        if column == 0:
            if role == Qt.ItemDataRole.DecorationRole:
                return self._thumbnail(item)
            return None

        if role == Qt.ItemDataRole.DisplayRole:
            values = (item.name, item.category, item.quantity_available,
                      item.condition, item.location)
            return values[column - 1]
        return None

    def _thumbnail(self, item: Item) -> Optional[QPixmap]:
        filename = item.thumbnail_path or item.image_path
        if not filename:
            return None

        cached = self.thumbnails.get(filename)
        if cached is not None:
            return cached

        _, thumb_path = get_image_paths(filename)
        pixmap = QPixmap(str(thumb_path))
        if pixmap.isNull():
            return None

        pixmap = pixmap.scaled(
            THUMB_SIZE, THUMB_SIZE,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.thumbnails.insert(filename, pixmap)
        return pixmap


class SearchBrowseTab(QWidget):

    def __init__(self, avl_tree: AVLTree, items_list: List[Item]) -> None:
        super().__init__()
        self.index = InventorySearch(avl_tree, items_list)
        self._build_ui()
        self._refresh_categories()
        self.run_search()

    # ----- building the screen -------------------------------------------------

    def _build_ui(self) -> None:
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText(
            "Search by name (e.g. digital) or exact Item ID (e.g. EQ-0001)")
        self.search_box.setClearButtonEnabled(True)
        self.search_box.textChanged.connect(self.run_search)

        self.category_box = QComboBox()
        self.category_box.currentIndexChanged.connect(self.run_search)

        self.sort_box = QComboBox()
        self.sort_box.addItem("Sort: Name (A-Z)", SORT_BY_NAME)
        self.sort_box.addItem("Sort: Category", SORT_BY_CATEGORY)
        self.sort_box.currentIndexChanged.connect(self.run_search)

        self.status_label = QLabel()

        self.model = InventoryTableModel()
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setIconSize(QSize(THUMB_SIZE, THUMB_SIZE))
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(THUMB_SIZE + 8)
        self.table.setColumnWidth(0, THUMB_SIZE + 14)
        self.table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch)
        self.table.selectionModel().currentRowChanged.connect(self._on_row_changed)

        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setFixedSize(DETAIL_IMAGE_SIZE)
        self.image_label.setStyleSheet("border: 1px solid gray;")

        self.detail_values: List[QLabel] = []
        form = QFormLayout()
        for field in DETAIL_FIELDS:
            value = QLabel("-")
            value.setWordWrap(True)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.detail_values.append(value)
            form.addRow(f"{field}:", value)

        detail_panel = QWidget()
        detail_panel.setFixedWidth(DETAIL_IMAGE_SIZE.width() + 30)
        detail_layout = QVBoxLayout(detail_panel)
        detail_layout.addWidget(QLabel("<b>Item Details</b>"))
        detail_layout.addWidget(self.image_label)
        detail_layout.addLayout(form)
        detail_layout.addStretch()

        top_row = QHBoxLayout()
        top_row.addWidget(self.search_box, 3)
        top_row.addWidget(self.category_box, 1)
        top_row.addWidget(self.sort_box, 1)

        body = QHBoxLayout()
        body.addWidget(self.table, 1)
        body.addWidget(detail_panel)

        layout = QVBoxLayout(self)
        layout.addLayout(top_row)
        layout.addWidget(self.status_label)
        layout.addLayout(body)

        self.clear_details()

    def _refresh_categories(self) -> None:
        current = self.category_box.currentText()
        self.category_box.blockSignals(True)
        self.category_box.clear()
        self.category_box.addItem(ALL_CATEGORIES)
        self.category_box.addItems(self.index.categories())
        self.category_box.setCurrentIndex(max(self.category_box.findText(current), 0))
        self.category_box.blockSignals(False)

    # ----- searching -----------------------------------------------------------

    def run_search(self, *_args: Any) -> None:
        category = self.category_box.currentText()
        if category == ALL_CATEGORIES:
            category = None
        sort_by = self.sort_box.currentData()

        start = time.perf_counter()
        results = self.index.search(self.search_box.text(), category, sort_by)
        elapsed_ms = (time.perf_counter() - start) * 1000

        self.model.set_items(results)
        self.clear_details()
        if len(results) == 1:
            self.table.setCurrentIndex(self.model.index(0, 0))

        self.status_label.setText(f"{len(results)} item(s) found in {elapsed_ms:.2f} ms")
        logger.debug("Search %r category=%r sort=%s -> %d results in %.3f ms",
                     self.search_box.text(), category, sort_by,
                     len(results), elapsed_ms)

    # ----- details -------------------------------------------------------------

    def _on_row_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        if current.isValid():
            self.show_details(self.model.item_at(current.row()))
        else:
            self.clear_details()

    def show_details(self, item: Item) -> None:
        full_path, _ = get_image_paths(item.image_path)
        _, thumb_path = get_image_paths(item.thumbnail_path or item.image_path)

        pixmap = QPixmap(str(full_path)) if full_path else QPixmap()
        if pixmap.isNull() and thumb_path:
            pixmap = QPixmap(str(thumb_path))

        if pixmap.isNull():
            self.image_label.setText("No Image")
        else:
            self.image_label.setPixmap(pixmap.scaled(
                self.image_label.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))

        values = [
            item.item_id, item.name, item.category, item.manufacturer,
            item.model, item.serial_no,
            f"{item.quantity_available} of {item.quantity_total}",
            item.condition, item.location,
        ]
        for label, value in zip(self.detail_values, values):
            label.setText("-" if value in (None, "") else str(value))

    def clear_details(self) -> None:
        self.image_label.setText("No item selected")
        for label in self.detail_values:
            label.setText("-")

    # ----- called by other screens ---------------------------------------------

    def on_item_added(self, item: Item) -> None:
        self.index.add_item(item)
        self._refresh_categories()
        self.run_search()

    def refresh(self) -> None:
        self.index.invalidate()
        self.run_search()


if __name__ == "__main__":
    # Stand-alone demo with dummy items (no database or main window needed).
    import sys

    SAMPLE_COUNT = 12  # change to 5000 to test the "under 100 ms" requirement

    BASES = [
        ("Digital Multimeter", "Multimeter"),
        ("Analog Oscilloscope", "Oscilloscope"),
        ("DC Power Supply", "Power Supply"),
        ("Soldering Iron", "Hand Tools"),
        ("Screwdriver Set", "Hand Tools"),
        ("Function Generator", "Signal Equipment"),
    ]
    CONDITIONS = ["Good", "Good", "Damaged"]

    logging.basicConfig(level=logging.DEBUG, format="%(levelname)s | %(message)s")

    tree = AVLTree()
    sample_items: List[Item] = []
    for number in range(SAMPLE_COUNT):
        name, category = BASES[number % len(BASES)]
        sample = Item(
            item_id=f"EQ-{number + 1:04d}",
            name=f"{name} {number + 1}",
            category=category,
            quantity_total=5,
            quantity_available=number % 6,
            manufacturer="Demo Maker",
            model=f"M-{number + 1}",
            serial_no=f"SN-{number + 1:05d}",
            location=f"Shelf {chr(65 + number % 4)}",
            condition=CONDITIONS[number % len(CONDITIONS)],
        )
        sample_items.append(sample)
        tree.insert(sample, key=sample.name.lower())

    app = QApplication(sys.argv)
    window = SearchBrowseTab(tree, sample_items)
    window.setWindowTitle("Search & Browse - demo")
    window.resize(1100, 600)
    window.show()
    sys.exit(app.exec())