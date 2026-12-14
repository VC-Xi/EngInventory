import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from uuid import uuid4

from ..db.db_manager import DB_PATH, get_connection, record_audit


def get_unreserved_quantity(
    item_id: str,
    conn: Optional[sqlite3.Connection] = None,
    db_path: str | Path = DB_PATH,
) -> int:
    """
    Return the available stock that has not been reserved
    by waitlist entries marked as ready.

    Waiting entries do not reserve stock yet.
    Ready entries reserve their entire requested quantity.
    """
    if conn is None:
        with get_connection(db_path) as own_conn:
            return get_unreserved_quantity(
                item_id,
                conn=own_conn,
                db_path=db_path,
            )

    item = conn.execute(
        """
        SELECT quantity_available
        FROM items
        WHERE item_id = ?
        """,
        (item_id,),
    ).fetchone()

    if item is None:
        raise ValueError("Item was not found.")

    reserved = conn.execute(
        """
        SELECT COALESCE(SUM(quantity), 0) AS total_reserved
        FROM waitlist
        WHERE item_id = ? AND status = 'ready'
        """,
        (item_id,),
    ).fetchone()["total_reserved"]

    return max(0, item["quantity_available"] - reserved)


def promote_waitlist(
    item_id: str,
    conn: Optional[sqlite3.Connection] = None,
    db_path: str | Path = DB_PATH,
) -> list[str]:
    """
    Promote eligible waitlist requests to ready status.

    Requests are processed in FIFO order:
    1. Older requests are considered first.
    2. A request is promoted only if its full quantity
       can be reserved.
    3. If the oldest waiting request cannot be fulfilled,
       newer requests are not skipped or promoted.

    Returns a list of the entry IDs that were promoted.

    If a connection is supplied, the caller manages the
    transaction. Otherwise, this function creates and
    commits its own transaction.
    """
    own_connection = conn is None

    if own_connection:
        conn = get_connection(db_path)
        conn.execute("BEGIN IMMEDIATE")

    try:
        item = conn.execute(
            """
            SELECT name, quantity_available
            FROM items
            WHERE item_id = ?
            """,
            (item_id,),
        ).fetchone()

        if item is None:
            raise ValueError("Item was not found.")

        # Existing ready requests already have reserved stock.
        existing_reservations = conn.execute(
            """
            SELECT COALESCE(SUM(quantity), 0) AS total_reserved
            FROM waitlist
            WHERE item_id = ? AND status = 'ready'
            """,
            (item_id,),
        ).fetchone()["total_reserved"]

        remaining_stock = max(
            0,
            item["quantity_available"] - existing_reservations,
        )

        waiting_entries = conn.execute(
            """
            SELECT entry_id, requester_id, requester_name, quantity
            FROM waitlist
            WHERE item_id = ? AND status = 'waiting'
            ORDER BY requested_at ASC, rowid ASC
            """,
            (item_id,),
        ).fetchall()

        promoted_entries = []

        for entry in waiting_entries:
            requested_quantity = entry["quantity"]

            # Strict FIFO: do not skip an older request
            # just because a newer request needs fewer units.
            if requested_quantity > remaining_stock:
                break

            conn.execute(
                """
                UPDATE waitlist
                SET status = 'ready'
                WHERE entry_id = ? AND status = 'waiting'
                """,
                (entry["entry_id"],),
            )

            # Notify the borrower that the complete request
            # is now reserved and ready for collection.
            notif_id = str(uuid4())
            notification_date = datetime.now(timezone.utc).isoformat()

            conn.execute(
                """
                INSERT INTO notifications (
                    notif_id,
                    recipient_id,
                    title,
                    message,
                    date
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    notif_id,
                    entry["requester_id"],
                    "Equipment Ready",
                    (
                        f"Your request for {requested_quantity} unit(s) "
                        f"of {item['name']} is now ready for collection. "
                        "Please claim it and select a due date."
                    ),
                    notification_date,
                ),
            )

            promoted_entries.append(entry["entry_id"])
            remaining_stock -= requested_quantity

        if own_connection:
            conn.commit()

        return promoted_entries

    except Exception:
        if own_connection:
            conn.rollback()
        raise

    finally:
        if own_connection:
            conn.close()


def claim_waitlist_request(
    entry_id: str,
    borrower_id: str,
    due_at: str,
    db_path: str | Path = DB_PATH,
) -> dict:
    """
    Allow a borrower to collect a ready waitlist request.

    Claiming a request:
    1. Checks that the request belongs to the borrower.
    2. Checks that its status is ready.
    3. Validates a fresh due date.
    4. Creates an actual loan.
    5. Decreases the item's available quantity.
    6. Marks the waitlist entry as fulfilled.
    """
    if not entry_id or not borrower_id:
        raise ValueError("Entry ID and borrower ID are required.")

    # Reuse the same five-day due-date validation as normal borrowing.
    from .borrow import _validate_due_date

    validated_due_date = _validate_due_date(due_at)

    conn = get_connection(db_path)

    try:
        conn.execute("BEGIN IMMEDIATE")

        entry = conn.execute(
            """
            SELECT
                entry_id,
                item_id,
                requester_id,
                requester_name,
                quantity,
                reasons_borrowed,
                status
            FROM waitlist
            WHERE entry_id = ?
            """,
            (entry_id,),
        ).fetchone()

        if entry is None:
            raise ValueError("Waitlist request was not found.")

        if entry["requester_id"] != borrower_id:
            raise PermissionError("You cannot claim another user's request.")

        if entry["status"] != "ready":
            raise ValueError("This request is not ready for collection.")

        borrower = conn.execute(
            """
            SELECT username, role
            FROM users
            WHERE user_id = ? AND is_active = 1
            """,
            (borrower_id,),
        ).fetchone()

        if borrower is None:
            raise ValueError("Borrower account was not found or is inactive.")

        if borrower["role"] not in ("faculty", "student"):
            raise PermissionError("Administrators cannot borrow equipment.")

        item = conn.execute(
            """
            SELECT name, quantity_available
            FROM items
            WHERE item_id = ?
            """,
            (entry["item_id"],),
        ).fetchone()

        if item is None:
            raise ValueError("The associated item was not found.")

        quantity = entry["quantity"]

        # The reserved stock should still be available.
        if item["quantity_available"] < quantity:
            raise ValueError(
                "The reserved stock is no longer available. "
                "Please contact an administrator."
            )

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
                entry["item_id"],
                borrower_id,
                borrower["username"],
                borrower["role"],
                entry["reasons_borrowed"],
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
                entry["item_id"],
            ),
        )

        conn.execute(
            """
            UPDATE waitlist
            SET status = 'fulfilled'
            WHERE entry_id = ?
            """,
            (entry_id,),
        )

        record_audit(
            actor=borrower_id,
            action="claim_waitlist",
            details=(
                f"Claimed {quantity} unit(s) of {item['name']} "
                f"from waitlist entry {entry_id}. Loan ID: {loan_id}."
            ),
            conn=conn,
            db_path=db_path,
        )

        conn.commit()

        return {
            "status": "borrowed",
            "entry_id": entry_id,
            "loan_id": loan_id,
            "item_id": entry["item_id"],
            "item_name": item["name"],
            "quantity": quantity,
            "due_at": validated_due_date,
            "message": "Reserved equipment successfully collected.",
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def cancel_waitlist_request(
    entry_id: str,
    requester_id: str,
    db_path: str | Path = DB_PATH,
) -> dict:
    """
    Allow the original requester to cancel a waitlist entry.

    Cancelling a ready entry releases its reservation.
    The next eligible FIFO requests are then considered.
    """
    if not entry_id or not requester_id:
        raise ValueError("Entry ID and requester ID are required.")

    conn = get_connection(db_path)

    try:
        conn.execute("BEGIN IMMEDIATE")

        entry = conn.execute(
            """
            SELECT entry_id, item_id, requester_id, status
            FROM waitlist
            WHERE entry_id = ?
            """,
            (entry_id,),
        ).fetchone()

        if entry is None:
            raise ValueError("Waitlist request was not found.")

        if entry["requester_id"] != requester_id:
            raise PermissionError("You cannot cancel another user's request.")

        if entry["status"] not in ("waiting", "ready"):
            raise ValueError("This request can no longer be cancelled.")

        conn.execute(
            """
            UPDATE waitlist
            SET status = 'cancelled'
            WHERE entry_id = ?
            """,
            (entry_id,),
        )

        # If this request had reserved stock, that stock
        # can now be offered to the next FIFO requests.
        promoted_entries = promote_waitlist(
            entry["item_id"],
            conn=conn,
        )

        record_audit(
            actor=requester_id,
            action="cancel_waitlist",
            details=f"Cancelled waitlist entry {entry_id}.",
            conn=conn,
            db_path=db_path,
        )

        conn.commit()

        return {
            "status": "cancelled",
            "entry_id": entry_id,
            "promoted_entries": promoted_entries,
            "message": "Waitlist request cancelled successfully.",
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()
