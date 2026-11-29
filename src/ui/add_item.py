"""Screen for adding items, uploading pictures, and exporting reports."""

from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from src.dsa.avl_tree import AVLTree
from src.models.entities import Item
from src.services.image_service import save_equipment_image
from src.services.report_service import (
    export_inventory_csv, export_inventory_pdf, export_loans_csv,
)


class AddItemTab(QWidget):

    def __init__(self, avl_tree: AVLTree, items_list: list,
                 on_item_added: Optional[Callable] = None,
                 loans_list: Optional[list] = None) -> None:
        """Sets up the Add Item screen.
        Time: O(n).
        """
        super().__init__()
        self.avl_tree = avl_tree
        self.items_list = items_list
        self.on_item_added = on_item_added
        self.loans_list = [] if loans_list is None else loans_list
        self.image_path = None
        self.setup_ui()
        self.clear_form()

    def setup_ui(self) -> None:
        """Creates the input boxes and buttons.
        Time: O(1).
        """
        self.id_input = QLineEdit()
        self.id_input.setReadOnly(True)
        self.name_input = QLineEdit()
        self.category_input = QComboBox()
        self.category_input.setEditable(True)
        self.category_input.addItems(["Oscilloscope", "Multimeter", "Hand Tools", "Power Supply"])
        self.manufacturer_input = QLineEdit()
        self.model_input = QLineEdit()
        self.serial_input = QLineEdit()
        self.qty_input = QSpinBox()
        self.qty_input.setRange(1, 999)
        self.location_input = QLineEdit()
        self.condition_input = QComboBox()
        self.condition_input.addItems(["Good", "Damaged", "Lost"])

        form = QFormLayout()
        form.addRow("Item ID:", self.id_input)
        form.addRow("Equipment Name:", self.name_input)
        form.addRow("Category:", self.category_input)
        form.addRow("Manufacturer:", self.manufacturer_input)
        form.addRow("Model:", self.model_input)
        form.addRow("Serial Number:", self.serial_input)
        form.addRow("Quantity:", self.qty_input)
        form.addRow("Location:", self.location_input)
        form.addRow("Condition:", self.condition_input)

        buttons = QHBoxLayout()
        self.add_button(buttons, "Save Item", self.save_item)
        self.add_button(buttons, "Clear", self.clear_form)
        form.addRow(buttons)

        right = QVBoxLayout()
        self.preview_label = QLabel()
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setFixedSize(220, 160)
        right.addWidget(self.preview_label)
        self.add_button(right, "Upload Image", self.pick_image)
        self.add_button(right, "Inventory CSV", lambda: self.export(
            export_inventory_csv, self.items_list, "inventory.csv"))
        self.add_button(right, "Inventory PDF", lambda: self.export(
            export_inventory_pdf, self.items_list, "inventory.pdf"))
        self.add_button(right, "Borrowing History CSV", lambda: self.export(
            export_loans_csv, self.loans_list, "loans.csv"))

        layout = QHBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(right)

    def add_button(self, layout, text: str, action: Callable) -> None:
        """Creates a button and connects it to its action.
        Time: O(1).
        """
        button = QPushButton(text)
        button.clicked.connect(lambda: action())
        layout.addWidget(button)

    def generate_id(self) -> str:
        """Looks for the highest ID and returns the next one.
        Time: O(n).
        """
        highest = 0
        for item in self.items_list:
            highest = max(highest, int(item.item_id[3:]))
        return f"EQ-{highest + 1:04d}"

    def pick_image(self) -> None:
        """Lets the user choose a picture and shows a preview.
        Time: O(n), n is the image size.
        """
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Image", "", "Images (*.jpg *.jpeg *.png)")
        if path:
            self.image_path = path
            self.preview_label.setPixmap(QPixmap(path).scaled(
                200, 150, Qt.AspectRatioMode.KeepAspectRatio))

    def save_item(self) -> None:
        """Checks the inputs, then adds the new item.
        Time: O(n + m), n is the number of items and m is the image size.
        """
        name = self.name_input.text().strip()
        category = self.category_input.currentText().strip()
        manufacturer = self.manufacturer_input.text().strip()
        model = self.model_input.text().strip()
        serial = self.serial_input.text().strip()
        location = self.location_input.text().strip()

        if not all([name, category, manufacturer, model, serial, location]):
            QMessageBox.warning(self, "Error", "Please fill in all fields.")
            return

        for item in self.items_list:
            if (item.serial_no or "").lower() == serial.lower():
                QMessageBox.warning(self, "Error", "Serial number already exists.")
                return

        item_id = self.id_input.text()
        filename = None
        if self.image_path:
            try:
                filename = save_equipment_image(self.image_path, item_id)
            except (ValueError, OSError) as error:
                QMessageBox.warning(self, "Image Error", str(error))
                return

        quantity = self.qty_input.value()
        item = Item(
            item_id=item_id, name=name, category=category,
            quantity_total=quantity, quantity_available=quantity,
            manufacturer=manufacturer, model=model, serial_no=serial,
            location=location, condition=self.condition_input.currentText(),
            image_path=filename, thumbnail_path=filename,
        )
        self.items_list.append(item)
        self.avl_tree.insert(item, key=item.name.lower())
        if self.on_item_added:
            self.on_item_added(item)

        QMessageBox.information(self, "Success", "Item added successfully!")
        self.clear_form()

    def clear_form(self) -> None:
        """Clears the boxes and shows the next ID.
        Time: O(n).
        """
        for box in [self.name_input, self.manufacturer_input, self.model_input,
                    self.serial_input, self.location_input]:
            box.clear()
        self.id_input.setText(self.generate_id())
        self.category_input.setCurrentIndex(0)
        self.condition_input.setCurrentIndex(0)
        self.qty_input.setValue(1)
        self.image_path = None
        self.preview_label.setText("No Image Selected")

    def export(self, export_function: Callable, records: list, filename: str) -> None:
        """Asks where to save the report, then exports it.
        Time: O(n log n).
        """
        path, _ = QFileDialog.getSaveFileName(self, "Save Report", filename)
        if not path:
            return
        try:
            export_function(records, path)
            QMessageBox.information(self, "Success", "Report exported!")
        except OSError as error:
            QMessageBox.warning(self, "Export Error", str(error))