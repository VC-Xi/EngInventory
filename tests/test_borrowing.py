from datetime import date, timedelta
from pathlib import Path
import tempfile

from src.db.db_manager import get_connection, init_db
from src.services.borrow import borrow_item, request_return, confirm_return
from src.services.waitlist import claim_waitlist_request


def get_item_stock(db_path, item_id):
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT quantity_available FROM items WHERE item_id = ?",
            (item_id,),
        ).fetchone()
        return row["quantity_available"]
    finally:
        conn.close()


def get_waitlist_status(db_path, entry_id):
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT status FROM waitlist WHERE entry_id = ?",
            (entry_id,),
        ).fetchone()
        return row["status"]
    finally:
        conn.close()


def run_tests():
    # Create a temporary database.
    with tempfile.TemporaryDirectory() as temp_dir:
        db_path = Path(temp_dir) / "test_inventory.db"
        schema_path = Path(__file__).resolve().parent.parent / "src" / "db" / "schema.sql"

        init_db(db_path=db_path, schema_path=schema_path)

        # Add sample users and one item.
        conn = get_connection(db_path)

        users = [
            ("student1", "Student One", "student"),
            ("student2", "Student Two", "student"),
            ("student3", "Student Three", "student"),
            ("admin1", "Administrator", "admin"),
        ]

        for user_id, username, role in users:
            conn.execute(
                """
                INSERT INTO users (
                    user_id, username, password_hash, salt,
                    role, is_active, created_at
                )
                VALUES (?, ?, 'test_hash', 'test_salt', ?, 1, ?)
                """,
                (user_id, username, role, date.today().isoformat()),
            )

        conn.execute(
            """
            INSERT INTO items (
                item_id, name, category,
                quantity_total, quantity_available,
                created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "ITEM001",
                "Digital Multimeter",
                "Testing Equipment",
                10,
                5,
                date.today().isoformat(),
                date.today().isoformat(),
            ),
        )

        conn.commit()
        conn.close()

        print("\n--- BORROWING AND WAITLIST TESTS ---\n")

        # TEST 1: Borrowing available stock.
        print("TEST 1: Immediate borrowing")

        first_loan = borrow_item(
            item_id="ITEM001",
            borrower_id="student1",
            quantity=2,
            reasons_borrowed="Laboratory experiment",
            due_at=(date.today() + timedelta(days=3)).isoformat(),
            db_path=db_path,
        )

        assert first_loan["status"] == "borrowed"
        assert get_item_stock(db_path, "ITEM001") == 3

        print("PASS: Student One borrowed 2 units.")
        print("Available stock:", get_item_stock(db_path, "ITEM001"))

        # TEST 2: Requesting more than available stock.
        print("\nTEST 2: Adding a request to the waitlist")

        second_request = borrow_item(
            item_id="ITEM001",
            borrower_id="student2",
            quantity=4,
            reasons_borrowed="Laboratory experiment",
            db_path=db_path,
        )

        assert second_request["status"] == "waiting"
        assert get_item_stock(db_path, "ITEM001") == 3

        print("PASS: Student Two was added to the waitlist.")
        print("Available stock remains:", get_item_stock(db_path, "ITEM001"))

        # TEST 3: A newer request cannot bypass the older request.
        print("\nTEST 3: FIFO ordering")

        third_request = borrow_item(
            item_id="ITEM001",
            borrower_id="student3",
            quantity=2,
            reasons_borrowed="Laboratory experiment",
            db_path=db_path,
        )

        assert third_request["status"] == "waiting"
        assert get_waitlist_status(db_path, third_request["entry_id"]) == "waiting"

        print("PASS: Student Three remains waiting.")
        print("The older request was not skipped.")

        # TEST 4: Borrower requests a return.
        print("\nTEST 4: Requesting equipment return")

        return_request = request_return(
            loan_id=first_loan["loan_id"],
            borrower_id="student1",
            db_path=db_path,
        )

        assert return_request["status"] == "return_requested"

        # Stock must not increase until an admin confirms.
        assert get_item_stock(db_path, "ITEM001") == 3

        print("PASS: Return request submitted.")
        print("Stock has not been restored yet.")

        # TEST 5: Admin confirms the physical return.
        print("\nTEST 5: Administrator confirms return")

        confirmation = confirm_return(
            loan_id=first_loan["loan_id"],
            admin_id="admin1",
            db_path=db_path,
        )

        assert confirmation["status"] == "returned"
        assert get_item_stock(db_path, "ITEM001") == 5

        assert get_waitlist_status(
            db_path, second_request["entry_id"]
        ) == "ready"

        assert get_waitlist_status(
            db_path, third_request["entry_id"]
        ) == "waiting"

        print("PASS: Stock restored to 5 units.")
        print("Student Two's 4-unit request is ready.")
        print("Student Three's request remains waiting.")

        # TEST 6: Borrower collects their reserved equipment.
        print("\nTEST 6: Claiming a ready request")

        second_loan = claim_waitlist_request(
            entry_id=second_request["entry_id"],
            borrower_id="student2",
            due_at=(date.today() + timedelta(days=5)).isoformat(),
            db_path=db_path,
        )

        assert second_loan["status"] == "borrowed"
        assert get_item_stock(db_path, "ITEM001") == 1

        assert get_waitlist_status(
            db_path, second_request["entry_id"]
        ) == "fulfilled"

        print("PASS: Student Two collected 4 units.")
        print("Available stock:", get_item_stock(db_path, "ITEM001"))

        # TEST 7: Return the second loan to promote the third request.
        print("\nTEST 7: Promoting the next FIFO request")

        request_return(
            loan_id=second_loan["loan_id"],
            borrower_id="student2",
            db_path=db_path,
        )

        confirm_return(
            loan_id=second_loan["loan_id"],
            admin_id="admin1",
            db_path=db_path,
        )

        assert get_item_stock(db_path, "ITEM001") == 5

        assert get_waitlist_status(
            db_path, third_request["entry_id"]
        ) == "ready"

        print("PASS: Student Three's request is now ready.")
        print("Available stock:", get_item_stock(db_path, "ITEM001"))

        print("\n--- ALL TESTS PASSED ---")


if __name__ == "__main__":
    run_tests()