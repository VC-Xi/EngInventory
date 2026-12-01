from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from uuid import uuid4

from ..db.db_manager import DB_PATH, get_connection, record_audit


MAX_BORROW_DAYS = 5


def _validate_due_date(due_at: str | date) -> str:
    """
    Validate the due date and return it as YYYY-MM-DD.

    The due date must be today or later, and cannot be
    more than MAX_BORROW_DAYS from today.
    """
    if isinstance(due_at, datetime):
        due_date = due_at.date()
    elif isinstance(due_at, date):
        due_date = due_at
    else:
        try:
            due_date = date.fromisoformat(str(due_at))
        except ValueError:
            raise ValueError("Due date must use the YYYY-MM-DD format.")

    today = date.today()
    latest_date = today + timedelta(days=MAX_BORROW_DAYS)

    if due_date < today:
        raise ValueError("The due date cannot be in the past.")

    if due_date > latest_date:
        raise ValueError(
            f"The maximum borrowing period is {MAX_BORROW_DAYS} days."
        )

    return due_date.isoformat()


def borrow_item(
    item_id: str,
    borrower_id: str,
    quantity: int,
    reasons_borrowed: str,
    due_at: Optional[str | date] = None,
    db_path: str | Path = DB_PATH,
) -> dict:
    """
    Borrow an item or create a waitlist request.

    Only one item type can be requested per transaction.
    If the full requested quantity is unavailable, the
    entire request is placed on the waitlist.

    A waitlisted request does not create a loan or reduce
    the item's physical available quantity.
    """
    if not item_id or not borrower_id:
        raise ValueError("Item ID and borrower ID are required.")

    if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity <= 0:
        raise ValueError("Quantity must be a positive whole number.")

    reasons_borrowed = reasons_borrowed.strip()

    if not reasons_borrowed:
        raise ValueError("A reason for borrowing is required.")

    if len(reasons_borrowed) > 250:
        raise ValueError("The reason cannot exceed 250 characters.")

    conn = get_connection(db_path)

    try:
        conn.execute("BEGIN IMMEDIATE")

        # Make sure the borrower has an active account.
        borrower = conn.execute(
            """
            SELECT user_id, username, role
            FROM users
            WHERE user_id = ? AND is_active = 1
            """,
            (borrower_id,),
        ).fetchone()

        if borrower is None:
            raise ValueError("Borrower account was not found or is inactive.")

        if borrower["role"] not in ("faculty", "student"):
            raise PermissionError("Administrators cannot borrow equipment.")

        # Get the requested item.
        item = conn.execute(
            """
            SELECT item_id, name, quantity_total, quantity_available
            FROM items
            WHERE item_id = ?
            """,
            (item_id,),
        ).fetchone()

        if item is None:
            raise ValueError("Item was not found.")

        if quantity > item["quantity_total"]:
            raise ValueError(
                "The requested quantity exceeds the item's total stock."
            )

        # Import here to avoid a circular import.
        from .waitlist import get_unreserved_quantity, promote_waitlist

        # Give older waitlist requests the first opportunity
        # to reserve any stock that has become available.
        promote_waitlist(item_id, conn=conn)

        # A waiting request must not be skipped by a newer borrower.
        older_waiting_request = conn.execute(
            """
            SELECT entry_id
            FROM waitlist
            WHERE item_id = ? AND status = 'waiting'
            ORDER BY requested_at ASC, rowid ASC
            LIMIT 1
            """,
            (item_id,),
        ).fetchone()

        unreserved_quantity = get_unreserved_quantity(
            item_id,
            conn=conn,
        )

        # If the entire request can be fulfilled immediately,
        # create a loan and reduce the available quantity.
        if older_waiting_request is None and unreserved_quantity >= quantity:
            if due_at is None:
                raise ValueError("A due date is required when borrowing immediately.")

            validated_due_date = _validate_due_date(due_at)

            loan_id = str(uuid4())
            borrowed_at = datetime.now(timezone.utc).isoformat()

            conn.execute(
                """
                INSERT INTO loans (
                    loan_id,
                    item_id,
                    borrower_id,
                    borrower_name,
                    role,
                    state,
                    reasons_borrowed,
                    quantity,
                    borrowed_at,
                    due_at,
                    status
                )
                VALUES (?, ?, ?, ?, ?, 'borrow', ?, ?, ?, ?, 'active')
                """,
                (
                    loan_id,
                    item_id,
                    borrower_id,
                    borrower["username"],
                    borrower["role"],
                    reasons_borrowed,
                    quantity,
                    borrowed_at,
                    validated_due_date,
                ),
            )

            conn.execute(
                """
                UPDATE items
                SET quantity_available = quantity_available - ?,
                    updated_at = ?
                WHERE item_id = ?
                """,
                (
                    quantity,
                    borrowed_at,
                    item_id,
                ),
            )

            record_audit(
                actor=borrower_id,
                action="borrow_item",
                details=(
                    f"Borrowed {quantity} unit(s) of "
                    f"{item['name']} (Item ID: {item_id})."
                ),
                conn=conn,
                db_path=db_path,
            )

            conn.commit()

            return {
                "status": "borrowed",
                "loan_id": loan_id,
                "item_id": item_id,
                "item_name": item["name"],
                "quantity": quantity,
                "due_at": validated_due_date,
                "message": "Item borrowed successfully.",
            }

        # Otherwise, place the entire request on the waitlist.
        # No loan is created and physical stock is unchanged.
        entry_id = str(uuid4())
        requested_at = datetime.now(timezone.utc).isoformat()

        conn.execute(
            """
            INSERT INTO waitlist (
                entry_id,
                item_id,
                requester_id,
                requester_name,
                role,
                reasons_borrowed,
                priority,
                requested_at,
                status,
                quantity
            )
            VALUES (?, ?, ?, ?, ?, ?, 1, ?, 'waiting', ?)
            """,
            (
                entry_id,
                item_id,
                borrower_id,
                borrower["username"],
                borrower["role"],
                reasons_borrowed,
                requested_at,
                quantity,
            ),
        )

        record_audit(
            actor=borrower_id,
            action="join_waitlist",
            details=(
                f"Requested {quantity} unit(s) of "
                f"{item['name']} (Item ID: {item_id})."
            ),
            conn=conn,
            db_path=db_path,
        )

        conn.commit()

        return {
            "status": "waiting",
            "entry_id": entry_id,
            "item_id": item_id,
            "item_name": item["name"],
            "quantity": quantity,
            "message": "The full request has been added to the waitlist.",
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def request_return(
    loan_id: str,
    borrower_id: str,
    db_path: str | Path = DB_PATH,
) -> dict:
    """
    Let a borrower request to return an active loan.

    This does not restore stock. An administrator must
    confirm that the equipment has physically been returned.
    """
    if not loan_id or not borrower_id:
        raise ValueError("Loan ID and borrower ID are required.")

    conn = get_connection(db_path)

    try:
        conn.execute("BEGIN IMMEDIATE")

        loan = conn.execute(
            """
            SELECT loan_id, item_id, borrower_id, state, status
            FROM loans
            WHERE loan_id = ?
            """,
            (loan_id,),
        ).fetchone()

        if loan is None:
            raise ValueError("Loan was not found.")

        if loan["borrower_id"] != borrower_id:
            raise PermissionError("You cannot request the return of another user's loan.")

        if loan["status"] != "active":
            raise ValueError("This loan is not currently active.")

        if loan["state"] == "return":
            raise ValueError("A return request has already been submitted.")

        conn.execute(
            """
            UPDATE loans
            SET state = 'return'
            WHERE loan_id = ?
            """,
            (loan_id,),
        )

        record_audit(
            actor=borrower_id,
            action="request_return",
            details=f"Requested return for loan {loan_id}.",
            conn=conn,
            db_path=db_path,
        )

        conn.commit()

        return {
            "status": "return_requested",
            "loan_id": loan_id,
            "message": "Return request submitted. Awaiting administrator confirmation.",
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def confirm_return(
    loan_id: str,
    admin_id: str,
    db_path: str | Path = DB_PATH,
) -> dict:
    """
    Confirm that an administrator has physically received
    the returned equipment.

    This restores the item's available quantity and then
    attempts to promote waitlist requests in FIFO order.
    """
    if not loan_id or not admin_id:
        raise ValueError("Loan ID and administrator ID are required.")

    conn = get_connection(db_path)

    try:
        conn.execute("BEGIN IMMEDIATE")

        # Verify that the person confirming the return is
        # an active administrator.
        admin = conn.execute(
            """
            SELECT user_id
            FROM users
            WHERE user_id = ?
              AND role = 'admin'
              AND is_active = 1
            """,
            (admin_id,),
        ).fetchone()

        if admin is None:
            raise PermissionError("Only an active administrator can confirm returns.")

        loan = conn.execute(
            """
            SELECT loan_id, item_id, borrower_id, quantity, state, status
            FROM loans
            WHERE loan_id = ?
            """,
            (loan_id,),
        ).fetchone()

        if loan is None:
            raise ValueError("Loan was not found.")

        if loan["status"] != "active":
            raise ValueError("This loan has already been returned.")

        if loan["state"] != "return":
            raise ValueError("The borrower has not submitted a return request.")

        item = conn.execute(
            """
            SELECT name, quantity_total, quantity_available
            FROM items
            WHERE item_id = ?
            """,
            (loan["item_id"],),
        ).fetchone()

        if item is None:
            raise ValueError("The associated item was not found.")

        returned_at = datetime.now(timezone.utc).isoformat()

        conn.execute(
            """
            UPDATE loans
            SET status = 'returned',
                returned_at = ?
            WHERE loan_id = ?
            """,
            (returned_at, loan_id),
        )

        conn.execute(
            """
            UPDATE items
            SET quantity_available = quantity_available + ?,
                updated_at = ?
            WHERE item_id = ?
            """,
            (
                loan["quantity"],
                returned_at,
                loan["item_id"],
            ),
        )

        # Attempt to reserve the newly available stock
        # for the oldest waitlist requests.
        from .waitlist import promote_waitlist

        promoted_entries = promote_waitlist(
            loan["item_id"],
            conn=conn,
        )

        record_audit(
            actor=admin_id,
            action="confirm_return",
            details=(
                f"Confirmed return of {loan['quantity']} unit(s) "
                f"of {item['name']} (Loan ID: {loan_id})."
            ),
            conn=conn,
            db_path=db_path,
        )

        conn.commit()

        return {
            "status": "returned",
            "loan_id": loan_id,
            "item_id": loan["item_id"],
            "quantity_returned": loan["quantity"],
            "promoted_entries": promoted_entries,
            "message": "Return confirmed and item stock restored.",
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()
