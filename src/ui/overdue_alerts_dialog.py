from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from PySide6.QtCore import QFile
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import QDialog, QHeaderView, QTableWidgetItem, QVBoxLayout

from src.dsa.min_heap import OverdueMinHeap


def _get_field(item, field: str, default=""):
    if isinstance(item, dict):
        return item.get(field, default)
    return getattr(item, field, default)


def extract_sorted_loans_from_heap(
    heap: OverdueMinHeap,
    *,
    only_past_due: bool = False,
    reference_iso: str | None = None,
) -> list:
    ordered = []
    cutoff = reference_iso or datetime.now(timezone.utc).isoformat()

    while True:
        loan = heap.extract_min()
        if loan is None:
            break

        due_at = str(_get_field(loan, "due_at", ""))
        if only_past_due and due_at and due_at > cutoff:
            continue

        ordered.append(loan)

    return ordered


class OverdueAlertDialog(QDialog):
    def __init__(
        self,
        ui_path: str | Path,
        loans: list | None = None,
        heap: OverdueMinHeap | None = None,
        *,
        only_past_due: bool = False,
        on_refresh: Callable[[], list] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.only_past_due = only_past_due
        self._on_refresh = on_refresh

        initial_items = list(loans) if loans is not None else []
        if not initial_items and heap is not None:
            raw_heap = getattr(heap, "_heap", None) or getattr(heap, "heap", None)
            if isinstance(raw_heap, list):
                initial_items = list(raw_heap)

        self._source_loans: list = initial_items

        ui_file = QFile(str(ui_path))
        if not ui_file.open(QFile.OpenModeFlag.ReadOnly):
            raise RuntimeError(f"Could not open UI file: {ui_path}")

        loader = QUiLoader()
        self.ui = loader.load(ui_file)
        ui_file.close()
        if self.ui is None:
            raise RuntimeError(f"Failed to load UI from: {ui_path}")

        self.setWindowTitle(self.ui.windowTitle() or "Overdue Loans Alert")
        self.setFixedSize(520, 300)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.ui)
        self.ui.show()

        self._configure_table()

        if hasattr(self.ui, "close_btn"):
            self.ui.close_btn.clicked.connect(self.accept)

        if hasattr(self.ui, "refresh_btn"):
            self.ui.refresh_btn.clicked.connect(self._handle_refresh)

        self.set_loans(self._source_loans, heap=heap)

    def _configure_table(self) -> None:
        if not hasattr(self.ui, "overdue_table"):
            return

        table = self.ui.overdue_table
        table.setFixedWidth(404)
        table.setHorizontalScrollBarPolicy(table.horizontalScrollBarPolicy())

        col_widths = [80, 100, 134, 90]
        header = table.horizontalHeader()
        header.setStretchLastSection(False)
        for col_idx, width in enumerate(col_widths):
            table.setColumnWidth(col_idx, width)
            header.setSectionResizeMode(col_idx, QHeaderView.ResizeMode.Fixed)

    def set_loans(self, loans: list, heap: OverdueMinHeap | None = None) -> None:
        self._source_loans = list(loans)
        target_heap = heap if heap is not None else OverdueMinHeap(items=list(self._source_loans))
        sorted_loans = extract_sorted_loans_from_heap(
            target_heap,
            only_past_due=self.only_past_due,
        )
        self._populate_table(sorted_loans)

    def _handle_refresh(self) -> None:
        if self._on_refresh is not None:
            fresh_loans = self._on_refresh()
            self.set_loans(fresh_loans)
        else:
            self.set_loans(list(self._source_loans))

    def _populate_table(self, sorted_loans: list) -> None:
        count = len(sorted_loans)
        if hasattr(self.ui, "summary_label"):
            self.ui.summary_label.setText(
                f"{count} overdue item{'s' if count != 1 else ''}"
            )

        if not hasattr(self.ui, "overdue_table"):
            return

        table = self.ui.overdue_table
        table.setRowCount(count)

        for row_idx, loan in enumerate(sorted_loans):
            values = [
                str(_get_field(loan, "loan_id", "")),
                str(_get_field(loan, "item_id", "")),
                str(_get_field(loan, "due_at", "")),
                str(_get_field(loan, "quantity", 1)),
            ]
            for col_idx, text in enumerate(values):
                table.setItem(row_idx, col_idx, QTableWidgetItem(text))