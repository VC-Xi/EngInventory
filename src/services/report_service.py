"""Makes the CSV and PDF reports."""

import csv
from types import SimpleNamespace

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from src.dsa.sorting import merge_sort


def sort_records(records: list, sort_by: str) -> list:
    """Sorts the records by the chosen field using merge sort.
    Time: O(n log n).
    """
    def get_key(record):
        value = getattr(record, sort_by)
        if value is None:
            return ""
        if isinstance(value, str):
            return value.lower()
        return value

    return merge_sort(records, get_key)


def write_csv(records: list, headers: list, output_path: str) -> None:
    """Writes the headers and records into a CSV file.
    Time: O(n).
    """
    with open(output_path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(headers)
        for record in records:
            writer.writerow([getattr(record, header) for header in headers])


def export_inventory_csv(items: list, output_path: str, sort_by: str = "name") -> None:
    """Sorts the items and saves them as a CSV file.
    Time: O(n log n).
    """
    headers = [
        "item_id", "name", "category", "manufacturer", "model", "serial_no",
        "quantity_total", "quantity_available", "condition", "location",
    ]
    write_csv(sort_records(items, sort_by), headers, output_path)


def export_loans_csv(loans: list, output_path: str, sort_by: str = "borrowed_at") -> None:
    """Sorts the loans and saves them as a CSV file.
    Time: O(n log n).
    """
    headers = [
        "loan_id", "item_id", "borrower_id", "borrower_name", "role",
        "quantity", "reasons_borrowed", "borrowed_at", "due_at",
        "returned_at", "state", "status",
    ]
    write_csv(sort_records(loans, sort_by), headers, output_path)


def export_returns_csv(returns: list, output_path: str, sort_by: str = "returned_at") -> None:
    """Saves the verified returns (what was really received) as a CSV file.
    `returns` are dicts from return_verification.get_returns().
    Time: O(n log n).
    """
    headers = [
        "return_id", "loan_id", "item_id", "item_name", "borrower_id",
        "borrower_name", "quantity_borrowed", "quantity_received",
        "quantity_missing", "condition", "days_late", "notes",
        "received_by", "returned_at",
    ]
    records = [SimpleNamespace(**row) for row in returns]
    write_csv(sort_records(records, sort_by), headers, output_path)


def export_inventory_pdf(items: list, output_path: str, sort_by: str = "name") -> None:
    """Sorts the items and saves them as a PDF file.
    Time: O(n log n).
    """
    pdf = canvas.Canvas(output_path, pagesize=letter)
    top = letter[1] - 50

    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(40, top, "EngInventory - Equipment Report")
    pdf.setFont("Helvetica", 9)
    y = top - 30

    for item in sort_records(items, sort_by):
        if y < 50:
            pdf.showPage()
            pdf.setFont("Helvetica", 9)
            y = top

        line = (
            f"{item.item_id} | {item.name} | {item.category} | "
            f"{item.serial_no} | {item.quantity_available}/{item.quantity_total} | "
            f"{item.condition} | {item.location}"
        )
        pdf.drawString(40, y, line[:105])
        y -= 15

    pdf.save()