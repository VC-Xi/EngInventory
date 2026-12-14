"""Notifications (reads and writes the `notifications` table).

Who gets notified
- borrower : return verified / return reversed / waitlist request ready
             (the waitlist one is written by waitlist.promote_waitlist)
- admins   : a borrower asked to return something

Every writer takes an optional open connection so the notification is saved in
the same transaction as the change that caused it.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from uuid import uuid4

from src.db.db_manager import DB_PATH, get_connection


def add_notification(
    conn: sqlite3.Connection,
    recipient_id: str,
    title: str,
    message: str,
) -> str:
    """Insert one notification using the caller's connection. Time: O(1)."""
    notif_id = str(uuid4())
    conn.execute(
        """
        INSERT INTO notifications (notif_id, recipient_id, title, message, date)
        VALUES (?, ?, ?, ?, ?)
        """,
        (notif_id, recipient_id, title, message, datetime.now(timezone.utc).isoformat()),
    )
    return notif_id


def notify_admins(title: str, message: str, db_path: str | Path = DB_PATH) -> int:
    """Send one notification to every active admin. Returns how many were sent."""
    conn = get_connection(db_path)
    try:
        admins = conn.execute(
            "SELECT user_id FROM users WHERE role = 'admin' AND is_active = 1"
        ).fetchall()
        for admin in admins:
            add_notification(conn, admin["user_id"], title, message)
        conn.commit()
        return len(admins)
    finally:
        conn.close()


def get_notifications(
    user_id: str,
    unread_only: bool = False,
    limit: int = 200,
    db_path: str | Path = DB_PATH,
) -> list[dict]:
    """Newest first. Uses idx_notifications_recipient_read. Time: O(log n + k)."""
    query = "SELECT * FROM notifications WHERE recipient_id = ?"
    params: list = [user_id]
    if unread_only:
        query += " AND is_read = 0"
    query += " ORDER BY date DESC, rowid DESC LIMIT ?"
    params.append(int(limit))

    conn = get_connection(db_path)
    try:
        return [dict(row) for row in conn.execute(query, params).fetchall()]
    finally:
        conn.close()


def count_unread(user_id: str, db_path: str | Path = DB_PATH) -> int:
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM notifications WHERE recipient_id = ? AND is_read = 0",
            (user_id,),
        ).fetchone()
        return int(row["n"])
    finally:
        conn.close()


def mark_read(notif_id: str, user_id: str, db_path: str | Path = DB_PATH) -> bool:
    """Mark one notification read. A user can only touch their own."""
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "UPDATE notifications SET is_read = 1 WHERE notif_id = ? AND recipient_id = ?",
            (notif_id, user_id),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def mark_all_read(user_id: str, db_path: str | Path = DB_PATH) -> int:
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "UPDATE notifications SET is_read = 1 WHERE recipient_id = ? AND is_read = 0",
            (user_id,),
        )
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def get_my_waitlist(user_id: str, db_path: str | Path = DB_PATH) -> list[dict]:
    """The user's own waiting / ready waitlist requests (oldest first)."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT w.entry_id, w.item_id, i.name AS item_name, w.quantity,
                   w.status, w.requested_at
            FROM waitlist w
            JOIN items i ON i.item_id = w.item_id
            WHERE w.requester_id = ? AND w.status IN ('waiting', 'ready')
            ORDER BY w.requested_at ASC, w.rowid ASC
            """,
            (user_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()
