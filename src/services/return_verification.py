"""Admin return verification (F7) and undo of the last return (F9).

Flow
1. Borrower presses "Request Return"          -> borrow.request_return  (loans.state = 'return')
2. Admin inspects the equipment and fills in
   condition + quantity received               -> verify_return
3. verify_return, in ONE transaction:
     - closes the loan (status = 'returned')
     - writes a row in `returns`    (feeds reports / history)
     - fixes the stock               (see table below)
     - promotes the waitlist         (waitlist.promote_waitlist)
     - notifies the borrower
     - writes the audit log
4. undo_return reverses step 3 for the most recent return.

Stock rules (received = units handed back, missing = borrowed - received)
    Good     received units go back to quantity_available
    Damaged  received units are NOT available again (they stay in quantity_total)
    Lost     nothing came back: received must be 0
    missing  units are written off: quantity_total -= missing
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4

from src.db.db_manager import DB_PATH, get_connection, record_audit
from src.services.notification_service import add_notification
from src.services.waitlist import promote_waitlist

CONDITIONS = ("Good", "Damaged", "Lost")


def _days_late(due_at: str) -> int:
    try:
        due = date.fromisoformat(str(due_at)[:10])
    except ValueError:
        return 0
    return max(0, (date.today() - due).days)


def _require_admin(conn, admin_id: str) -> None:
    row = conn.execute(
        "SELECT 1 FROM users WHERE user_id = ? AND role = 'admin' AND is_active = 1",
        (admin_id,),
    ).fetchone()
    if row is None:
        raise PermissionError("Only an active administrator can verify returns.")


# --------------------------------------------------------------- verify
def verify_return(
    loan_id: str,
    admin_id: str,
    condition: str,
    quantity_received: int,
    notes: str = "",
    db_path: str | Path = DB_PATH,
) -> dict:
    """Verify a requested return and apply it to stock, waitlist and reports.

    Time: O(w) where w is the number of waiting requests for the item.
    """
    if not loan_id or not admin_id:
        raise ValueError("Loan ID and administrator ID are required.")
    if condition not in CONDITIONS:
        raise ValueError("Condition must be Good, Damaged or Lost.")
    if (
        not isinstance(quantity_received, int)
        or isinstance(quantity_received, bool)
        or quantity_received < 0
    ):
        raise ValueError("Quantity received must be a whole number (0 or more).")
    notes = (notes or "").strip()
    if len(notes) > 250:
        raise ValueError("Notes cannot exceed 250 characters.")

    conn = get_connection(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        _require_admin(conn, admin_id)

        loan = conn.execute(
            """
            SELECT loan_id, item_id, borrower_id, borrower_name, quantity,
                   due_at, state, status
            FROM loans WHERE loan_id = ?
            """,
            (loan_id,),
        ).fetchone()
        if loan is None:
            raise ValueError("Loan was not found.")
        if loan["status"] != "active":
            raise ValueError("This loan has already been returned.")
        if loan["state"] != "return":
            raise ValueError("The borrower has not submitted a return request.")

        borrowed = loan["quantity"]
        if quantity_received > borrowed:
            raise ValueError(
                f"Quantity received ({quantity_received}) is more than the "
                f"quantity borrowed ({borrowed})."
            )
        if condition == "Lost" and quantity_received != 0:
            raise ValueError("A 'Lost' return must have a quantity received of 0.")
        if condition != "Lost" and quantity_received == 0:
            raise ValueError(
                "Quantity received is 0. Choose 'Lost' if nothing was handed back."
            )

        item = conn.execute(
            "SELECT name FROM items WHERE item_id = ?", (loan["item_id"],)
        ).fetchone()
        if item is None:
            raise ValueError("The associated item was not found.")

        missing = borrowed - quantity_received
        restock = quantity_received if condition == "Good" else 0
        returned_at = datetime.now(timezone.utc).isoformat()
        late = _days_late(loan["due_at"])

        conn.execute(
            "UPDATE loans SET status = 'returned', returned_at = ? WHERE loan_id = ?",
            (returned_at, loan_id),
        )
        conn.execute(
            """
            UPDATE items
            SET quantity_available = quantity_available + ?,
                quantity_total = quantity_total - ?,
                updated_at = ?
            WHERE item_id = ?
            """,
            (restock, missing, returned_at, loan["item_id"]),
        )

        # Stock is fixed first, then the queue is given the chance to use it.
        promoted = promote_waitlist(loan["item_id"], conn=conn)

        return_id = str(uuid4())
        conn.execute(
            """
            INSERT INTO returns (
                return_id, loan_id, item_id, borrower_id, borrower_name,
                quantity_borrowed, quantity_received, quantity_missing,
                condition, notes, received_by, returned_at, days_late,
                promoted_entries
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                return_id, loan_id, loan["item_id"], loan["borrower_id"],
                loan["borrower_name"], borrowed, quantity_received, missing,
                condition, notes, admin_id, returned_at, late,
                ",".join(promoted),
            ),
        )

        summary = f"{quantity_received} of {borrowed} unit(s) of {item['name']} received ({condition})"
        if missing:
            summary += f", {missing} unit(s) recorded as missing"
        if notes:
            summary += f". Note: {notes}"
        add_notification(
            conn,
            loan["borrower_id"],
            "Return verified" if condition == "Good" and not missing else "Return verified with issues",
            summary + ".",
        )

        record_audit(
            actor=admin_id,
            action="verify_return",
            details=f"Loan {loan_id}: {summary}. Late by {late} day(s).",
            conn=conn,
            db_path=db_path,
        )
        conn.commit()

        return {
            "status": "returned",
            "return_id": return_id,
            "loan_id": loan_id,
            "item_id": loan["item_id"],
            "item_name": item["name"],
            "borrower_name": loan["borrower_name"],
            "condition": condition,
            "quantity_borrowed": borrowed,
            "quantity_received": quantity_received,
            "quantity_missing": missing,
            "days_late": late,
            "restocked": restock,
            "promoted_entries": promoted,
            "message": "Return verified. " + summary + ".",
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ----------------------------------------------------------------- undo
def undo_return(
    return_id: str,
    admin_id: str,
    db_path: str | Path = DB_PATH,
) -> dict:
    """Reverse one verified return (F9). The controller pops the id off a Stack.

    Refuses when the reversal is no longer safe: the units were borrowed again,
    or a request promoted by this return has already been collected.
    """
    if not return_id or not admin_id:
        raise ValueError("Return ID and administrator ID are required.")

    conn = get_connection(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        _require_admin(conn, admin_id)

        ret = conn.execute("SELECT * FROM returns WHERE return_id = ?", (return_id,)).fetchone()
        if ret is None:
            raise ValueError("Return was not found.")
        if ret["undone"]:
            raise ValueError("This return has already been undone.")

        loan = conn.execute(
            "SELECT status FROM loans WHERE loan_id = ?", (ret["loan_id"],)
        ).fetchone()
        if loan is None or loan["status"] != "returned":
            raise ValueError("The loan is no longer in a returned state.")

        # 1. Put promoted waitlist requests back in the queue.
        promoted = [e for e in ret["promoted_entries"].split(",") if e]
        for entry_id in promoted:
            entry = conn.execute(
                "SELECT status, requester_id FROM waitlist WHERE entry_id = ?", (entry_id,)
            ).fetchone()
            if entry is None or entry["status"] != "ready":
                raise ValueError(
                    "Cannot undo: a waitlist request promoted by this return has "
                    "already been collected or cancelled."
                )
        for entry_id in promoted:
            entry = conn.execute(
                "SELECT requester_id FROM waitlist WHERE entry_id = ?", (entry_id,)
            ).fetchone()
            conn.execute("UPDATE waitlist SET status = 'waiting' WHERE entry_id = ?", (entry_id,))
            conn.execute(
                """
                DELETE FROM notifications
                WHERE recipient_id = ? AND title = 'Equipment Ready' AND date >= ?
                """,
                (entry["requester_id"], ret["returned_at"]),
            )

        # 2. Reverse the stock change.
        restocked = ret["quantity_received"] if ret["condition"] == "Good" else 0
        item = conn.execute(
            "SELECT name, quantity_available FROM items WHERE item_id = ?", (ret["item_id"],)
        ).fetchone()
        reserved = conn.execute(
            """
            SELECT COALESCE(SUM(quantity), 0) AS n FROM waitlist
            WHERE item_id = ? AND status = 'ready'
            """,
            (ret["item_id"],),
        ).fetchone()["n"]
        if item["quantity_available"] - restocked < reserved:
            raise ValueError(
                "Cannot undo: the returned units are already reserved or borrowed again."
            )

        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            UPDATE items
            SET quantity_available = quantity_available - ?,
                quantity_total = quantity_total + ?,
                updated_at = ?
            WHERE item_id = ?
            """,
            (restocked, ret["quantity_missing"], now, ret["item_id"]),
        )

        # 3. Re-open the loan as a pending return request.
        conn.execute(
            "UPDATE loans SET status = 'active', state = 'return', returned_at = NULL WHERE loan_id = ?",
            (ret["loan_id"],),
        )
        conn.execute("UPDATE returns SET undone = 1 WHERE return_id = ?", (return_id,))

        add_notification(
            conn,
            ret["borrower_id"],
            "Return reversed",
            f"The return of {item['name']} was reversed by an administrator and is "
            "waiting to be verified again.",
        )
        record_audit(
            actor=admin_id,
            action="undo_return",
            details=f"Undid return {return_id} (Loan ID: {ret['loan_id']}).",
            conn=conn,
            db_path=db_path,
        )
        conn.commit()

        return {
            "status": "undone",
            "return_id": return_id,
            "loan_id": ret["loan_id"],
            "item_id": ret["item_id"],
            "message": f"Return of {item['name']} was undone. The loan is open again.",
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# -------------------------------------------------------------- queries
def get_loans_for_review(view: str, db_path: str | Path = DB_PATH) -> list[dict]:
    """Rows for the Returns Review table.

    view: 'pending'  (return requested, not yet verified)
          'active'   (everything currently out)
          'history'  (returned loans, with what was verified)
          'all'      (every loan ever made)
    """
    where = {
        "pending": "l.status = 'active' AND l.state = 'return'",
        "active": "l.status = 'active'",
        "history": "l.status = 'returned'",
        "all": "1 = 1",
    }.get(view)
    if where is None:
        raise ValueError(f"Unknown view: {view}")

    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            f"""
            SELECT l.loan_id, l.item_id, i.name AS item_name, l.borrower_id,
                   l.borrower_name, l.role, l.quantity, l.reasons_borrowed,
                   l.borrowed_at, l.due_at, l.returned_at, l.state, l.status,
                   r.return_id, r.condition AS return_condition,
                   r.quantity_received, r.quantity_missing, r.notes AS return_notes,
                   r.received_by, r.days_late
            FROM loans l
            JOIN items i ON i.item_id = l.item_id
            LEFT JOIN returns r
                   ON r.loan_id = l.loan_id AND r.undone = 0
            WHERE {where}
            """
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_returns(db_path: str | Path = DB_PATH) -> list[dict]:
    """Every verified (not undone) return, for the CSV report."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT r.return_id, r.loan_id, r.item_id, i.name AS item_name,
                   r.borrower_id, r.borrower_name, r.quantity_borrowed,
                   r.quantity_received, r.quantity_missing, r.condition,
                   r.notes, r.received_by, r.returned_at, r.days_late
            FROM returns r JOIN items i ON i.item_id = r.item_id
            WHERE r.undone = 0
            """
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()
