
import hashlib
import hmac
import re
import secrets
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4

from ..db.db_manager import DB_PATH, get_connection, record_audit

STUDENT_ID_PATTERN = re.compile(r"^\d{2}-[1-4]-\d{5}$")

# Password security settings
HASH_ALGORITHM = "sha256"
HASH_ITERATIONS = 310_000
SALT_LENGTH = 16

# Available account roles
PUBLIC_ROLES = ("student", "faculty")
ALL_ROLES = ("student", "faculty", "admin")


def _hash_password(password: str, salt: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256."""
    password_bytes = password.encode("utf-8")
    salt_bytes = bytes.fromhex(salt)

    hashed = hashlib.pbkdf2_hmac(
        HASH_ALGORITHM,
        password_bytes,
        salt_bytes,
        HASH_ITERATIONS,
    )

    return hashed.hex()


def _validate_password(password: str) -> None:
    """Check whether a password meets the minimum requirements."""
    if not isinstance(password, str):
        raise ValueError("Password must be a string.")

    if len(password) < 8:
        raise ValueError("Password must contain at least 8 characters.")

    if not password.strip():
        raise ValueError("Password cannot be empty.")


def _validate_username(username: str) -> str:
    """Validate and normalize a username."""
    if not isinstance(username, str):
        raise ValueError("Username must be a string.")

    username = username.strip()

    if not username:
        raise ValueError("Username cannot be empty.")

    if len(username) > 100:
        raise ValueError("Username cannot exceed 100 characters.")

    return username


def _insert_user(
    conn,
    username: str,
    password: str,
    role: str,
    db_path: str | Path,
    actor: str,
    action: str,
) -> dict:
    """Insert a user account using an existing database connection."""
    username = _validate_username(username)
    _validate_password(password)

    if role == "student" and not STUDENT_ID_PATTERN.fullmatch(username):
        raise ValueError(
            "Student username/ID must follow YY-Y-NNNNN (e.g., 25-1-00091)."
        )

    if role not in ALL_ROLES:
        raise ValueError("Invalid user role.")

    user_id = str(uuid4())
    salt = secrets.token_hex(SALT_LENGTH)
    password_hash = _hash_password(password, salt)
    created_at = datetime.now(timezone.utc).isoformat()

    conn.execute(
        """
        INSERT INTO users (
            user_id,
            username,
            password_hash,
            salt,
            role,
            is_active,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, 1, ?)
        """,
        (
            user_id,
            username,
            password_hash,
            salt,
            role,
            created_at,
        ),
    )

    record_audit(
        actor=actor,
        action=action,
        details=f"Created {role} account: {username}.",
        conn=conn,
        db_path=db_path,
    )

    return {
        "user_id": user_id,
        "username": username,
        "role": role,
        "is_active": True,
        "created_at": created_at,
    }


def _require_admin(conn, admin_id: str) -> dict:
    """Verify that an administrator account is active."""
    admin = conn.execute(
        """
        SELECT user_id, username, role
        FROM users
        WHERE user_id = ?
          AND role = 'admin'
          AND is_active = 1
        """,
        (admin_id,),
    ).fetchone()

    if admin is None:
        raise PermissionError("Administrator access is required.")

    return dict(admin)


def register_user(
    username: str,
    password: str,
    role: str = "student",
    db_path: str | Path = DB_PATH,
) -> dict:
    """
    Register a new student or faculty account.

    Public registration cannot create administrator accounts.
    """
    if role not in PUBLIC_ROLES:
        raise ValueError(
            "Public registration is only available for students and faculty."
        )

    conn = get_connection(db_path)

    try:
        conn.execute("BEGIN IMMEDIATE")

        account = _insert_user(
            conn=conn,
            username=username,
            password=password,
            role=role,
            db_path=db_path,
            actor="system",
            action="register_user",
        )

        conn.commit()
        return account

    except Exception as error:
        conn.rollback()

        if "UNIQUE constraint failed" in str(error):
            raise ValueError("That username is already taken.") from error

        raise

    finally:
        conn.close()


def create_user_by_admin(
    admin_id: str,
    username: str,
    password: str,
    role: str,
    db_path: str | Path = DB_PATH,
) -> dict:
    """
    Allow an active administrator to create any account type,
    including another administrator account.
    """
    if role not in ALL_ROLES:
        raise ValueError("Invalid user role.")

    conn = get_connection(db_path)

    try:
        conn.execute("BEGIN IMMEDIATE")

        _require_admin(conn, admin_id)

        account = _insert_user(
            conn=conn,
            username=username,
            password=password,
            role=role,
            db_path=db_path,
            actor=admin_id,
            action="admin_create_user",
        )

        conn.commit()
        return account

    except Exception as error:
        conn.rollback()

        if "UNIQUE constraint failed" in str(error):
            raise ValueError("That username is already taken.") from error

        raise

    finally:
        conn.close()


def has_admin(db_path: str | Path = DB_PATH) -> bool:
    """True when at least one active administrator account exists."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT 1 FROM users WHERE role = 'admin' AND is_active = 1 LIMIT 1"
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def create_first_admin(
    username: str,
    password: str,
    db_path: str | Path = DB_PATH,
) -> dict:
    """
    First-run setup: create the very first administrator.

    Only works while NO active administrator exists, so it cannot be used
    later to grant admin rights. No default password is shipped with the app.
    """
    conn = get_connection(db_path)

    try:
        conn.execute("BEGIN IMMEDIATE")

        existing = conn.execute(
            "SELECT 1 FROM users WHERE role = 'admin' AND is_active = 1 LIMIT 1"
        ).fetchone()
        if existing is not None:
            raise PermissionError("An administrator already exists.")

        account = _insert_user(
            conn=conn,
            username=username,
            password=password,
            role="admin",
            db_path=db_path,
            actor="system",
            action="create_first_admin",
        )

        conn.commit()
        return account

    except Exception as error:
        conn.rollback()

        if "UNIQUE constraint failed" in str(error):
            raise ValueError("That username is already taken.") from error

        raise

    finally:
        conn.close()


def list_users(admin_id: str, db_path: str | Path = DB_PATH) -> list[dict]:
    """All accounts (no password data). Administrators only."""
    conn = get_connection(db_path)

    try:
        _require_admin(conn, admin_id)
        rows = conn.execute(
            """
            SELECT user_id, username, role, is_active, created_at
            FROM users
            ORDER BY username COLLATE NOCASE
            """
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def authenticate_user(
    username: str,
    password: str,
    db_path: str | Path = DB_PATH,
) -> dict | None:
    """
    Verify login credentials.

    Returns a safe account dictionary if successful.
    Returns None if the username/password is incorrect
    or the account is inactive.
    """
    if not isinstance(username, str) or not isinstance(password, str):
        return None

    username = username.strip()

    if not username or not password:
        return None

    conn = get_connection(db_path)

    try:
        user = conn.execute(
            """
            SELECT user_id, username, password_hash, salt, role, is_active
            FROM users
            WHERE username = ?
            """,
            (username,),
        ).fetchone()

        if user is None or not user["is_active"]:
            return None

        try:
            calculated_hash = _hash_password(password, user["salt"])
        except (ValueError, TypeError):
            return None

        if not hmac.compare_digest(calculated_hash, user["password_hash"]):
            return None

        record_audit(
            actor=user["user_id"],
            action="sign_in",
            details=f"User signed in: {user['username']}.",
            conn=conn,
            db_path=db_path,
        )

        conn.commit()

        return {
            "user_id": user["user_id"],
            "username": user["username"],
            "role": user["role"],
            "is_active": bool(user["is_active"]),
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def get_user_account(
    user_id: str,
    db_path: str | Path = DB_PATH,
) -> dict | None:
    """Retrieve an account without exposing its password data."""
    if not user_id:
        raise ValueError("User ID is required.")

    conn = get_connection(db_path)

    try:
        user = conn.execute(
            """
            SELECT user_id, username, role, is_active, created_at
            FROM users
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()

        if user is None:
            return None

        account = dict(user)
        account["is_active"] = bool(account["is_active"])

        return account

    finally:
        conn.close()


def set_user_active(
    admin_id: str,
    user_id: str,
    is_active: bool,
    db_path: str | Path = DB_PATH,
) -> dict:
    """
    Allow an administrator to activate or deactivate an account.

    Prevents an administrator from deactivating their own account
    or deactivating the last active administrator.
    """
    if not isinstance(is_active, bool):
        raise ValueError("is_active must be True or False.")

    conn = get_connection(db_path)

    try:
        conn.execute("BEGIN IMMEDIATE")

        _require_admin(conn, admin_id)

        if admin_id == user_id and not is_active:
            raise ValueError("You cannot deactivate your own account.")

        target = conn.execute(
            """
            SELECT user_id, username, role, is_active
            FROM users
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()

        if target is None:
            raise ValueError("User account was not found.")

        if not is_active and target["role"] == "admin" and target["is_active"]:
            active_admins = conn.execute(
                """
                SELECT COUNT(*) AS total
                FROM users
                WHERE role = 'admin' AND is_active = 1
                """
            ).fetchone()["total"]

            if active_admins <= 1:
                raise ValueError("Cannot deactivate the last active administrator.")

        conn.execute(
            """
            UPDATE users
            SET is_active = ?
            WHERE user_id = ?
            """,
            (int(is_active), user_id),
        )

        record_audit(
            actor=admin_id,
            action="change_user_status",
            details=(
                f"Set account {target['username']} "
                f"active status to {is_active}."
            ),
            conn=conn,
            db_path=db_path,
        )

        conn.commit()

        return {
            "user_id": user_id,
            "username": target["username"],
            "is_active": is_active,
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def change_user_role(
    admin_id: str,
    user_id: str,
    new_role: str,
    db_path: str | Path = DB_PATH,
) -> dict:
    """Allow an administrator to change another user's role."""
    if new_role not in ALL_ROLES:
        raise ValueError("Invalid user role.")

    conn = get_connection(db_path)

    try:
        conn.execute("BEGIN IMMEDIATE")

        _require_admin(conn, admin_id)

        if admin_id == user_id:
            raise ValueError("You cannot change your own administrator role.")

        target = conn.execute(
            """
            SELECT user_id, username, role, is_active
            FROM users
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()

        if target is None:
            raise ValueError("User account was not found.")

        # Prevent removing the last active administrator.
        if (
            target["role"] == "admin"
            and target["is_active"]
            and new_role != "admin"
        ):
            active_admins = conn.execute(
                """
                SELECT COUNT(*) AS total
                FROM users
                WHERE role = 'admin' AND is_active = 1
                """
            ).fetchone()["total"]

            if active_admins <= 1:
                raise ValueError("Cannot remove the last active administrator.")

        conn.execute(
            """
            UPDATE users
            SET role = ?
            WHERE user_id = ?
            """,
            (new_role, user_id),
        )

        record_audit(
            actor=admin_id,
            action="change_user_role",
            details=(
                f"Changed {target['username']}'s role "
                f"from {target['role']} to {new_role}."
            ),
            conn=conn,
            db_path=db_path,
        )

        conn.commit()

        return {
            "user_id": user_id,
            "username": target["username"],
            "old_role": target["role"],
            "new_role": new_role,
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()
