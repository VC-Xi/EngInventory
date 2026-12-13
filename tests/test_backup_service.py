import logging
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path

from src.db.db_manager import get_connection, init_db
from src.services.backup_service import create_backup, list_backups, restore_backup

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "src" / "db" / "schema.sql"
ADMIN_ID = "admin1"
STUDENT_ID = "student1"
IMAGE_NAME = "ITEM001_aaaa1111.png"


class TestBackupService(unittest.TestCase):
    """Every test works inside its own temporary folder, never the real app data."""

    def setUp(self) -> None:
        self.app_dir = Path(tempfile.mkdtemp(prefix="eng_backup_test_"))
        self.addCleanup(self._cleanup)

        for folder in ("images", "thumbnails", "backups", "logs"):
            (self.app_dir / folder).mkdir()

        self.db_path = self.app_dir / "inventory.db"
        init_db(db_path=self.db_path, schema_path=SCHEMA_PATH)

        self._add_user(ADMIN_ID, "admin", "admin")
        self._add_user(STUDENT_ID, "student", "student")
        self._add_item("ITEM001", "Anti-Static Wrist Strap", IMAGE_NAME)
        (self.app_dir / "images" / IMAGE_NAME).write_bytes(b"original-image")
        (self.app_dir / "thumbnails" / IMAGE_NAME).write_bytes(b"original-thumb")

    def _cleanup(self) -> None:
        # The audit logger keeps app.log open; close it so Windows can delete the folder.
        logger = logging.getLogger(f"eng_inventory.audit.{self.app_dir / 'logs' / 'app.log'}")
        for handler in list(logger.handlers):
            handler.close()
            logger.removeHandler(handler)
        shutil.rmtree(self.app_dir, ignore_errors=True)

    def _run(self, sql: str, params: tuple = ()) -> None:
        conn = get_connection(self.db_path)
        try:
            conn.execute(sql, params)
            conn.commit()
        finally:
            conn.close()

    def _add_user(self, user_id: str, username: str, role: str) -> None:
        self._run(
            """
            INSERT INTO users (user_id, username, password_hash, salt, role, is_active, created_at)
            VALUES (?, ?, 'test_hash', 'test_salt', ?, 1, ?)
            """,
            (user_id, username, role, date.today().isoformat()),
        )

    def _add_item(
        self,
        item_id: str,
        name: str,
        image: str | None,
        category: str = "ESD Protection",
    ) -> None:
        today = date.today().isoformat()
        self._run(
            """
            INSERT INTO items (
                item_id, name, category, quantity_total, quantity_available,
                image_path, thumbnail_path, created_at, updated_at
            )
            VALUES (?, ?, ?, 5, 5, ?, ?, ?, ?)
            """,
            (item_id, name, category, image, image, today, today),
        )

    def _item_names(self) -> list[str]:
        conn = get_connection(self.db_path)
        try:
            rows = conn.execute("SELECT name FROM items ORDER BY name").fetchall()
        finally:
            conn.close()
        return [row["name"] for row in rows]

    def _audit_actions(self) -> list[str]:
        conn = get_connection(self.db_path)
        try:
            rows = conn.execute("SELECT action FROM audit_log").fetchall()
        finally:
            conn.close()
        return [row["action"] for row in rows]

    def _zip_names(self, zip_path: str | Path) -> list[str]:
        with zipfile.ZipFile(zip_path) as archive:
            return archive.namelist()

    def _item_names_in_backup(self, zip_path: str | Path) -> list[str]:
        extracted = self.app_dir / "extracted_copy.db"
        with zipfile.ZipFile(zip_path) as archive:
            extracted.write_bytes(archive.read("inventory.db"))
        conn = sqlite3.connect(str(extracted))
        try:
            return [row[0] for row in conn.execute("SELECT name FROM items ORDER BY name")]
        finally:
            conn.close()

    def _make_zip(self, zip_path: Path, entries: list[tuple[str, bytes]]) -> Path:
        with zipfile.ZipFile(zip_path, "w") as archive:
            for name, data in entries:
                archive.writestr(name, data)
        return zip_path

    def test_create_backup_zips_database_and_media(self) -> None:
        result = create_backup(ADMIN_ID, app_dir=self.app_dir)
        zip_path = Path(result["path"])

        self.assertEqual(result["status"], "created")
        self.assertTrue(zip_path.is_file())
        self.assertEqual(zip_path.parent, self.app_dir / "backups")
        names = self._zip_names(zip_path)
        self.assertIn("inventory.db", names)
        self.assertIn(f"images/{IMAGE_NAME}", names)
        self.assertIn(f"thumbnails/{IMAGE_NAME}", names)
        self.assertEqual(result["images_included"], 1)
        self.assertEqual(list((self.app_dir / "backups").glob("*.part")), [])

    def test_backup_holds_a_readable_database_copy(self) -> None:
        result = create_backup(ADMIN_ID, app_dir=self.app_dir)
        self.assertEqual(self._item_names_in_backup(result["path"]), ["Anti-Static Wrist Strap"])

    def test_backup_with_no_images_still_works(self) -> None:
        (self.app_dir / "images" / IMAGE_NAME).unlink()
        (self.app_dir / "thumbnails" / IMAGE_NAME).unlink()

        result = create_backup(ADMIN_ID, app_dir=self.app_dir)

        self.assertEqual(result["images_included"], 0)
        self.assertEqual(self._zip_names(result["path"]), ["inventory.db"])

    def test_backup_can_be_saved_to_another_folder(self) -> None:
        other = self.app_dir / "usb_drive"
        result = create_backup(ADMIN_ID, app_dir=self.app_dir, destination_dir=other)

        self.assertEqual(Path(result["path"]).parent, other)
        self.assertTrue(Path(result["path"]).is_file())

    def test_actions_are_written_to_the_audit_log(self) -> None:
        backup = create_backup(ADMIN_ID, app_dir=self.app_dir)
        self.assertIn("create_backup", self._audit_actions())

        restore_backup(backup["path"], ADMIN_ID, app_dir=self.app_dir)
        self.assertIn("restore_backup", self._audit_actions())

        log_text = (self.app_dir / "logs" / "app.log").read_text(encoding="utf-8")
        self.assertIn("create_backup", log_text)
        self.assertIn("restore_backup", log_text)

    def test_restore_brings_back_deleted_data(self) -> None:
        backup = create_backup(ADMIN_ID, app_dir=self.app_dir)

        self._run("DELETE FROM items WHERE item_id = ?", ("ITEM001",))
        self._add_item("ITEM002", "Precision Screwdriver Set", None, "Hand Tools")
        (self.app_dir / "images" / IMAGE_NAME).unlink()
        (self.app_dir / "thumbnails" / IMAGE_NAME).unlink()
        extra_image = self.app_dir / "images" / "ITEM002_bbbb2222.png"
        extra_image.write_bytes(b"new image")

        result = restore_backup(backup["path"], ADMIN_ID, app_dir=self.app_dir)

        self.assertEqual(result["status"], "restored")
        self.assertEqual(result["images_restored"], 1)
        self.assertEqual(self._item_names(), ["Anti-Static Wrist Strap"])
        self.assertEqual((self.app_dir / "images" / IMAGE_NAME).read_bytes(), b"original-image")
        self.assertEqual((self.app_dir / "thumbnails" / IMAGE_NAME).read_bytes(), b"original-thumb")
        self.assertFalse(extra_image.exists())

    def test_restore_saves_a_safety_copy_of_current_data(self) -> None:
        backup = create_backup(ADMIN_ID, app_dir=self.app_dir)
        self._add_item("ITEM002", "Precision Screwdriver Set", None, "Hand Tools")

        result = restore_backup(backup["path"], ADMIN_ID, app_dir=self.app_dir)
        safety = Path(result["safety_backup"])

        self.assertTrue(safety.is_file())
        self.assertNotEqual(safety, Path(backup["path"]))
        self.assertIn("Precision Screwdriver Set", self._item_names_in_backup(safety))
        self.assertNotIn("Precision Screwdriver Set", self._item_names())

    def test_restore_accepts_a_backup_from_outside_the_backups_folder(self) -> None:
        other = self.app_dir / "usb_drive"
        backup = create_backup(ADMIN_ID, app_dir=self.app_dir, destination_dir=other)
        self._add_item("ITEM002", "Precision Screwdriver Set", None, "Hand Tools")

        restore_backup(backup["path"], ADMIN_ID, app_dir=self.app_dir)

        self.assertEqual(self._item_names(), ["Anti-Static Wrist Strap"])

    def test_restore_works_while_another_connection_is_open(self) -> None:
        backup = create_backup(ADMIN_ID, app_dir=self.app_dir)
        self._add_item("ITEM002", "Precision Screwdriver Set", None, "Hand Tools")

        open_connection = get_connection(self.db_path)
        try:
            open_connection.execute("SELECT COUNT(*) FROM items").fetchall()
            restore_backup(backup["path"], ADMIN_ID, app_dir=self.app_dir)
        finally:
            open_connection.close()

        self.assertEqual(self._item_names(), ["Anti-Static Wrist Strap"])

    def test_only_active_admins_can_back_up_or_restore(self) -> None:
        backup = create_backup(ADMIN_ID, app_dir=self.app_dir)
        self._add_item("ITEM002", "Precision Screwdriver Set", None, "Hand Tools")

        for bad_id in (STUDENT_ID, "nobody", ""):
            with self.subTest(user=bad_id):
                with self.assertRaises(PermissionError):
                    create_backup(bad_id, app_dir=self.app_dir)
                with self.assertRaises(PermissionError):
                    restore_backup(backup["path"], bad_id, app_dir=self.app_dir)

        self._run("UPDATE users SET is_active = 0 WHERE user_id = ?", (ADMIN_ID,))
        with self.assertRaises(PermissionError):
            create_backup(ADMIN_ID, app_dir=self.app_dir)

        self.assertEqual(self._item_names(), ["Anti-Static Wrist Strap", "Precision Screwdriver Set"])

    def test_restore_rejects_bad_backup_files(self) -> None:
        backups = self.app_dir / "backups"
        fake = backups / "fake.zip"
        fake.write_text("this is not a zip file")
        no_db = self._make_zip(backups / "no_db.zip", [("images/a.png", b"x")])
        bad_db = self._make_zip(
            backups / "bad_db.zip",
            [("inventory.db", b"this is definitely not a sqlite database " * 20)],
        )

        for bad_file in (fake, no_db, bad_db):
            with self.subTest(file=bad_file.name):
                with self.assertRaises(ValueError):
                    restore_backup(bad_file, ADMIN_ID, app_dir=self.app_dir)

        with self.assertRaises(FileNotFoundError):
            restore_backup(backups / "missing.zip", ADMIN_ID, app_dir=self.app_dir)

        self.assertEqual(self._item_names(), ["Anti-Static Wrist Strap"])
        self.assertEqual(list(backups.glob("EngInventory_before_restore*")), [])

    def test_restore_rejects_paths_that_escape_the_folder(self) -> None:
        for bad_name in ("../evil.txt", "images/../../evil.txt", "/evil.txt", "..\\evil.txt"):
            with self.subTest(name=bad_name):
                evil = self.app_dir / "backups" / "evil.zip"
                with zipfile.ZipFile(evil, "w") as archive:
                    archive.write(self.db_path, "inventory.db")
                    archive.writestr(bad_name, "oops")
                with self.assertRaises(ValueError):
                    restore_backup(evil, ADMIN_ID, app_dir=self.app_dir)
                self.assertFalse((self.app_dir.parent / "evil.txt").exists())
                evil.unlink()

    def test_restore_rejects_backup_with_no_active_admin(self) -> None:
        broken_db = self.app_dir / "broken.db"
        shutil.copy(self.db_path, broken_db)
        conn = sqlite3.connect(str(broken_db))
        try:
            conn.execute("UPDATE users SET is_active = 0 WHERE role = 'admin'")
            conn.commit()
        finally:
            conn.close()

        no_admin = self.app_dir / "backups" / "no_admin.zip"
        with zipfile.ZipFile(no_admin, "w") as archive:
            archive.write(broken_db, "inventory.db")

        with self.assertRaises(ValueError):
            restore_backup(no_admin, ADMIN_ID, app_dir=self.app_dir)

        create_backup(ADMIN_ID, app_dir=self.app_dir)

    def test_list_backups_is_newest_first(self) -> None:
        self.assertEqual(list_backups(app_dir=self.app_dir), [])

        first = create_backup(ADMIN_ID, app_dir=self.app_dir)
        second = create_backup(ADMIN_ID, app_dir=self.app_dir)

        # Two backups made in the same second must not overwrite each other.
        self.assertNotEqual(first["path"], second["path"])
        listed = list_backups(app_dir=self.app_dir)
        self.assertEqual(
            [entry["file_name"] for entry in listed],
            [second["file_name"], first["file_name"]],
        )
        self.assertTrue(all(entry["size_bytes"] > 0 for entry in listed))


if __name__ == "__main__":
    unittest.main(verbosity=2)