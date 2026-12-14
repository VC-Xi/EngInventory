import sys
from dataclasses import dataclass
from pathlib import Path
from PySide6.QtWidgets import QApplication

from src.dsa.min_heap import OverdueMinHeap
from src.ui.overdue_alerts_dialog import OverdueAlertDialog


@dataclass
class Loan:
    loan_id: str
    item_id: str
    due_at: str
    quantity: int = 1


def main() -> int:
    app = QApplication(sys.argv)

    sample_loans = [
        Loan(loan_id="L-3", item_id="OSC-101", due_at="2026-12-10", quantity=1),
        Loan(loan_id="L-1", item_id="PWR-204", due_at="2026-11-25", quantity=2),
        Loan(loan_id="L-2", item_id="MLT-008", due_at="2026-12-01", quantity=1),
    ]

    project_root = Path(__file__).resolve().parent.parent
    ui_file = project_root / "src" / "ui" / "overdue_alerts_design.ui"
    dialog = OverdueAlertDialog(
        ui_path=ui_file,
        heap=OverdueMinHeap(items=sample_loans),
        only_past_due=False,
    )
    dialog.exec()
    return 0


if __name__ == "__main__":
    sys.exit(main())