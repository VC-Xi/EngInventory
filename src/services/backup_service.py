"""Backup and restore for EngInventory (Feature F12).

create_backup: zips the database, images and thumbnails into one .zip file.
restore_backup: checks a chosen .zip file and, only if it is a good backup,
    replaces the live database, images and thumbnails with its contents.
list_backups: lists the .zip files in the backups folder, newest first.

Only active administrators can back up or restore.

Time: every operation is O(B), where B is the total size in bytes of the
database and image files that are copied.
"""

import logging
import os
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from ..db.db_manager import APP_DIR, get_connection, record_audit

logger = logging.getLogger(__name__)

DB_NAME = "inventory.db"
MEDIA_FOLDERS = ("images", "thumbnails")
REQUIRED_TABLES = ("items", "loans", "waitlist", "users")
BACKUP_PREFIX = "EngInventory_backup"
SAFETY_PREFIX = "EngInventory_before_restore"


def _audit(app_dir: Path, actor: str, action: str, details: str) -> None:
    """Writes one line to the audit log and app.log.
    A failed audit write is logged but does not undo a finished backup/restore.
    Time: O(1).
    """
    try:
        record_audit(
            actor=actor,
            action=action,
            details=details,
            db_path=app_dir / DB_NAME,
            log_path=app_dir / "logs" / "app.log",
        )
    except (sqlite3.Error, OSError):
        logger.exception("Could not write the audit entry for %s.", action)


def _require_admin(db_path: Path, admin_id: str) -> None:
    """Raises PermissionError unless admin_id is an active administrator.
    Time: O(1).
    """
    if not db_path.is_file():
        raise FileNotFoundError("The inventory database was not found.")
    if not admin_id:
        raise PermissionError("Only an active administrator can back up or restore data.")

    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT 1
            FROM users
            WHERE user_id = ? AND role = 'admin' AND is_active = 1
            """,
            (admin_id,),
        ).fetchone()
    finally:
        conn.close()

    if row is None:
        raise PermissionError("Only an active administrator can back up or restore data.")


def _list_files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.iterdir() if path.is_file())


def _unique_zip_path(folder: Path, prefix: str) -> Path:
    stamp =datetime.now().strftime("%Y%m%d_%H%M%S")
    path = folder / f"{prefix}_{stamp}.zip"
    counter = 1
    while path.exists():
        path = folder / f"{prefix}_{stamp}_{counter}.zip"
        counter += 1
    return path


def _snapshot_database(db_path: Path, destination: Path) -> None:
    """Copies the live database with SQLite's own backup feature, so the copy
    is consistent even if the app is writing at that moment.
    Time: O(database size).
    """
    source = get_connection(db_path)
    try:
        target = sqlite3.connect(str(destination))
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()


def create_backup(
    admin_id: str,
    app_dir: str | Path = APP_DIR,
    destination_dir: Optional[str | Path] = None,
    prefix: str = BACKUP_PREFIX,
) -> dict:
    """Zips the database, images and thumbnails into a new backup file.

    The file goes in <app_dir>/backups unless destination_dir is given
    (for example a flash drive). The zip layout is:
        inventory.db, images/<file>, thumbnails/<file>

    Raises PermissionError if admin_id is not an active administrator.
    Time: O(B), B is the total size of the database and image files.
    """
    app_dir = Path(app_dir)
    db_path = app_dir / DB_NAME
    _require_admin(db_path, admin_id)

    folder = Path(destination_dir) if destination_dir else app_dir / "backups"
    folder.mkdir(parents=True, exist_ok=True)

    zip_path = _unique_zip_path(folder, prefix)
    part_path = zip_path.with_name(zip_path.name + ".part")
    image_count = 0

    try:
        with tempfile.TemporaryDirectory() as temp_name:
            snapshot = Path(temp_name) / DB_NAME
            _snapshot_database(db_path, snapshot)

            with zipfile.ZipFile(part_path, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.write(snapshot, DB_NAME)
                for media_folder in MEDIA_FOLDERS:
                    for file in _list_files(app_dir / media_folder):
                        archive.write(file, f"{media_folder}/{file.name}")
                        if media_folder == "images":
                            image_count += 1

        # Only a finished zip gets its real name, so a crash never leaves
        # a half-written backup that looks valid.
        os.replace(part_path, zip_path)
    except Exception:
        part_path.unlink(missing_ok=True)
        raise

    size = zip_path.stat().st_size
    _audit(
        app_dir,
        admin_id,
        "create_backup",
        f"Created backup {zip_path.name} ({image_count} image(s), {size} bytes).",
    )

    return {
        "status": "created",
        "path": str(zip_path),
        "file_name": zip_path.name,
        "size_bytes": size,
        "images_included": image_count,
        "message": "Backup created successfully.",
    }


def _classify_entry(name: str) -> Optional[tuple[str, str]]:
    """Decides what a zip entry is: ("db", name), ("images", file),
    ("thumbnails", file), or None for entries that are ignored.
    Raises ValueError for any path that tries to leave the target folder.
    Time: O(len(name)).
    """
    if name.endswith("/"):
        return None
    if "\\" in name or ":" in name or name.startswith("/"):
        raise ValueError(f"The backup contains an unsafe path: {name}")

    parts = name.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"The backup contains an unsafe path: {name}")

    if parts == [DB_NAME]:
        return ("db", DB_NAME)
    if len(parts) == 2 and parts[0] in MEDIA_FOLDERS:
        return (parts[0], parts[1])
    return None


def _extract_backup(backup_file: Path, staging: Path) -> int:
    """Unpacks the wanted files of a backup into a staging folder and
    returns how many images it holds.
    Time: O(B), B is the total size of the files in the zip.
    """
    try:
        archive = zipfile.ZipFile(backup_file)
    except zipfile.BadZipFile as error:
        raise ValueError("The selected file is not a valid backup (.zip) file.") from error

    with archive:
        if archive.testzip() is not None:
            raise ValueError("The backup file is damaged.")

        wanted = []
        for info in archive.infolist():
            kind = _classify_entry(info.filename)
            if kind is not None:
                wanted.append((info, kind))

        if not any(kind[0] == "db" for _, kind in wanted):
            raise ValueError("This is not an EngInventory backup: inventory.db is missing.")

        for media_folder in MEDIA_FOLDERS:
            (staging / media_folder).mkdir()

        image_count = 0
        for info, (kind, filename) in wanted:
            target = staging / DB_NAME if kind == "db" else staging / kind / filename
            with archive.open(info) as source, open(target, "wb") as destination:
                shutil.copyfileobj(source, destination)
            if kind == "images":
                image_count += 1

    return image_count


def _validate_database(db_file: Path) -> None:
    """Checks that the database from a backup is healthy and usable.
    Raises ValueError if it is damaged, missing tables, or has no active admin.
    Time: O(database size).
    """
    conn = sqlite3.connect(str(db_file))
    try:
        result = conn.execute("PRAGMA integrity_check").fetchone()
        if result is None or result[0] != "ok":
            raise ValueError("The database inside the backup is damaged.")

        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        missing = [name for name in REQUIRED_TABLES if name not in tables]
        if missing:
            raise ValueError(
                "The database inside the backup is missing tables: " + ", ".join(missing) + "."
            )

        admins = conn.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1"
        ).fetchone()[0]
        if admins < 1:
            raise ValueError(
                "The backup has no active administrator account, so nobody could "
                "manage the system after restoring it."
            )
    except sqlite3.DatabaseError as error:
        raise ValueError("The file inside the backup is not a valid database.") from error
    finally:
        conn.close()


def _replace_live_data(app_dir: Path, staging: Path) -> None:
    """Copies the staged database into the live one and swaps the media folders.
    The database is copied with SQLite's backup feature instead of replacing the
    file, because Windows refuses to replace a database file while any
    connection to it is still open. It goes first so a failure changes nothing else.
    Time: O(database size + number of files).
    """
    db_path = app_dir / DB_NAME
    source = sqlite3.connect(str(staging / DB_NAME))
    try:
        target = sqlite3.connect(str(db_path), timeout=10)
        try:
            source.backup(target)
        finally:
            target.close()
    except sqlite3.OperationalError as error:
        raise RuntimeError(
            "The database is in use. Close any other windows using it and try again."
        ) from error
    finally:
        source.close()

    for media_folder in MEDIA_FOLDERS:
        live = app_dir / media_folder
        if live.exists():
            shutil.rmtree(live)
        os.replace(staging / media_folder, live)


def restore_backup(
    backup_path: str | Path,
    admin_id: str,
    app_dir: str | Path = APP_DIR,
) -> dict:
    """Restores the database, images and thumbnails from a backup .zip file.

    Steps: check the admin, unpack to a staging folder, validate the database,
    save a safety backup of the current data, then swap the files in. If any
    check fails, nothing in the live data is changed.

    Raises PermissionError (not an admin), FileNotFoundError (no such file),
    ValueError (bad or unsafe backup) or RuntimeError (database in use).
    After a restore, the app must reload anything it built from the old
    database (lists, search structures).
    Time: O(B), B is the total size of the backup and the current data.
    """
    app_dir = Path(app_dir)
    db_path = app_dir / DB_NAME
    backup_file = Path(backup_path)
    _require_admin(db_path, admin_id)

    if not backup_file.is_file():
        raise FileNotFoundError("The backup file was not found.")

    with tempfile.TemporaryDirectory(dir=app_dir) as staging_name:
        staging = Path(staging_name)
        image_count = _extract_backup(backup_file, staging)
        _validate_database(staging / DB_NAME)

        safety = create_backup(admin_id, app_dir=app_dir, prefix=SAFETY_PREFIX)
        _replace_live_data(app_dir, staging)

    _audit(
        app_dir,
        admin_id,
        "restore_backup",
        f"Restored backup {backup_file.name}. "
        f"Previous data was saved as {safety['file_name']}.",
    )

    return {
        "status": "restored",
        "backup_file": backup_file.name,
        "images_restored": image_count,
        "safety_backup": safety["path"],
        "message": "Backup restored successfully. Reload the inventory to see the restored data.",
    }


def list_backups(app_dir: str | Path = APP_DIR) -> list[dict]:
    """Lists the backup files in <app_dir>/backups, newest first.
    Time: O(n log n), n is the number of backup files.
    """
    folder = Path(app_dir) / "backups"
    if not folder.is_dir():
        return []

    entries = []
    for path in folder.glob("*.zip"):
        if not path.is_file():
            continue
        stat = path.stat()
        entries.append(
            (
                stat.st_mtime,
                path.name,
                {
                    "file_name": path.name,
                    "path": str(path),
                    "size_bytes": stat.st_size,
                    "created_at": datetime.fromtimestamp(stat.st_mtime).isoformat(
                        timespec="seconds"
                    ),
                },
            )
        )

    entries.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
    return [entry[2] for entry in entries]