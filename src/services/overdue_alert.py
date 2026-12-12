from datetime import date, datetime
from pathlib import Path
from typing import Optional

from ..db.db_manager import DB_PATH, fetch_all
from ..dsa.min_heap import OverdueMinHeap
from ..models.entities import Loan


def _parse_due_date(due_at: object) -> Optional[date]:
    if isinstance(due_at, datetime):
        return due_at.date()
    if isinstance(due_at, date):
        return due_at
    if isinstance(due_at, str) and due_at.strip():
        try:
            return date.fromisoformat(due_at.strip()[:10])
        except ValueError:
            return None
    return None


def _row_to_loan(row: dict) -> Loan:
    return Loan(
        loan_id=row["loan_id"],
        item_id=row["item_id"],
        borrower_id=row["borrower_id"],
        borrower_name=row["borrower_name"],
        quantity=row["quantity"],
        borrowed_at=row["borrowed_at"],
        due_at=row["due_at"],
        reasons_borrowed=row["reasons_borrowed"],
        role=row.get("role", "student"),
        state=row.get("state", "borrow"),
        returned_at=row.get("returned_at"),
        status=row.get("status", "active"),
    )


class OverdueAlertService:
    def __init__(self, db_path: str | Path = DB_PATH):
        self.db_path = db_path

    def get_overdue_loans(self, as_of: Optional[date] = None) -> list[Loan]:
        """
        Return overdue active, unreturned Loan objects sorted from
        most overdue (earliest due_at) to least overdue using OverdueMinHeap.
        """
        reference_date = as_of or date.today()

        rows = fetch_all(
            """
            SELECT
                loan_id,
                item_id,
                borrower_id,
                borrower_name,
                role,
                state,
                quantity,
                borrowed_at,
                due_at,
                reasons_borrowed,
                returned_at,
                status
            FROM loans
            WHERE status = 'active'
              AND returned_at IS NULL
            """,
            db_path=self.db_path,
        )

        overdue_loans: list[Loan] = []
        for row in rows:
            due = _parse_due_date(row.get("due_at"))
            if due is not None and due < reference_date:
                overdue_loans.append(_row_to_loan(row))

        # Normalize key to a date object so YYYY-MM-DD strings compare reliably
        heap = OverdueMinHeap(
            items=overdue_loans,
            key=lambda loan: _parse_due_date(loan.due_at) or date.max,
        )

        sorted_overdue: list[Loan] = []
        while True:
            earliest = heap.extract_min()
            if earliest is None:
                break
            sorted_overdue.append(earliest)

        return sorted_overdue