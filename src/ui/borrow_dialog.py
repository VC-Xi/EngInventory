import re
from collections.abc import Callable
from pathlib import Path
from PySide6.QtCore import QDate, QFile
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import QDialog, QMessageBox, QVBoxLayout

from src.db.db_manager import DB_PATH, fetch_one
from src.services.borrow import MAX_BORROW_DAYS, borrow_item

STUDENT_ID_PATTERN = re.compile(r"^(\d{2})-([1-4])-(\d{5})$")


def validate_student_id(student_id: str) -> str:
    """Validate format YY-Y-NNNNN (2-digit freshman year, year 1-4, 5-digit number)."""
    cleaned = student_id.strip()
    match = STUDENT_ID_PATTERN.fullmatch(cleaned)
    if not match:
        raise ValueError(
            "Invalid Student ID format. Use YY-Y-NNNNN (e.g., 25-1-00091): "
            "2-digit freshman year, current year (1-4), and 5-digit school number."
        )

    freshman_yy = int(match.group(1))
    current_yy = int(QDate.currentDate().toString("yy"))
    if freshman_yy > current_yy:
        raise ValueError(
            f"Freshman year ({freshman_yy:02d}) cannot be later than current year ({current_yy:02d})."
        )

    return cleaned


def _verify_active_user_id(user_id: str, db_path: str | Path = DB_PATH) -> str:
    """Verify the logged-in user_id exists and is allowed to borrow."""
    user = fetch_one(
        """
        SELECT user_id, role, is_active
        FROM users
        WHERE user_id = ?
        """,
        (user_id,),
        db_path=db_path,
    )
    if user is None or not user["is_active"]:
        raise ValueError("Logged-in account was not found or is inactive.")
    if user["role"] not in ("student", "faculty"):
        raise PermissionError("Administrators cannot borrow equipment.")
    return str(user["user_id"])


def resolve_borrower_user_id(
    student_id: str,
    account_user_id: str = "",
    db_path: str | Path = DB_PATH,
) -> str:
    """Resolve borrower user_id from the logged-in account (or fallback to username)."""
    if account_user_id and account_user_id.strip():
        return _verify_active_user_id(account_user_id.strip(), db_path=db_path)

    user = fetch_one(
        """
        SELECT user_id, role, is_active
        FROM users
        WHERE username = ?
        """,
        (student_id,),
        db_path=db_path,
    )
    if user is None or not user["is_active"]:
        raise ValueError(f"No active account found for Student ID '{student_id}'.")
    if user["role"] not in ("student", "faculty"):
        raise PermissionError("Administrators cannot borrow equipment.")
    return str(user["user_id"])


class BorrowDialog(QDialog):
    def __init__(
        self,
        ui_path: str | Path,
        item_id: str,
        *,
        item_name: str = "",
        available_qty: int = 0,
        max_total_qty: int | None = None,
        waitlist_count: int = 0,
        default_borrower_id: str = "",
        db_path: str | Path = DB_PATH,
        on_borrow_completed: Callable[[dict], None] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.item_id = item_id
        self.account_user_id = default_borrower_id
        self.db_path = db_path
        self.on_borrow_completed = on_borrow_completed
        self.result: dict | None = None

        ui_file = QFile(str(ui_path))
        if not ui_file.open(QFile.OpenModeFlag.ReadOnly):
            raise RuntimeError(f"Could not open UI file: {ui_path}")

        loader = QUiLoader()
        self.ui = loader.load(ui_file)
        ui_file.close()
        if self.ui is None:
            raise RuntimeError(f"Failed to load UI from: {ui_path}")

        self.setWindowTitle(f"Borrow / Waitlist — {item_name or item_id}")
        self.setFixedSize(470, 420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.ui)
        self.ui.show()

        self.ui.item_ID_input.setText(
            f"{item_id} ({item_name})" if item_name else item_id
        )

        self.ui.studentID_input.clear()
        self.ui.studentID_input.setPlaceholderText("e.g. 25-1-00091")

        upper_bound = (
            max_total_qty
            if max_total_qty is not None
            else max(1, available_qty, 99)
        )
        self.ui.quantity_borrow_spin.setMinimum(1)
        self.ui.quantity_borrow_spin.setMaximum(max(1, upper_bound))
        self.ui.quantity_borrow_spin.setValue(1)

        today = QDate.currentDate()
        max_due = today.addDays(MAX_BORROW_DAYS)
        self.ui.due_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.ui.due_date_edit.setCalendarPopup(True)
        self.ui.due_date_edit.setMinimumDate(today)
        self.ui.due_date_edit.setMaximumDate(max_due)
        default_due = today.addDays(min(3, MAX_BORROW_DAYS))
        self.ui.due_date_edit.setDate(default_due)

        next_position = waitlist_count + 1
        self.ui.label.setText(f"Current Waitlist Position: {next_position}")
        self.ui.Borrow_btn.setText(
            "Borrow" if available_qty > 0 else "Join Waitlist"
        )
        self.ui.Borrow_btn.clicked.connect(self._on_submit)

    def _on_submit(self) -> None:
        raw_student_id = self.ui.studentID_input.text().strip()
        reason = self.ui.reason_borrowed_textedit.toPlainText().strip()
        quantity = int(self.ui.quantity_borrow_spin.value())
        due_at = self.ui.due_date_edit.date().toString("yyyy-MM-dd")

        try:
            student_id = validate_student_id(raw_student_id)
            borrower_user_id = resolve_borrower_user_id(
                student_id,
                account_user_id=self.account_user_id,
                db_path=self.db_path,
            )
            reason_with_id = (
                f"[Student ID: {student_id}] {reason}".strip()
            )

            self.result = borrow_item(
                item_id=self.item_id,
                borrower_id=borrower_user_id,
                quantity=quantity,
                reasons_borrowed=reason_with_id,
                due_at=due_at,
                db_path=self.db_path,
            )
            self.result["student_id"] = student_id
        except (ValueError, PermissionError, RuntimeError) as exc:
            QMessageBox.warning(self, "Borrow / Waitlist", str(exc))
            return

        if self.on_borrow_completed is not None:
            self.on_borrow_completed(self.result)

        QMessageBox.information(self, "Success", self.result["message"])
        self.accept()