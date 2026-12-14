import unittest
from src.db import db_manager


class TestDatabaseManager(unittest.TestCase):
    def setUp(self):
        # Create an in-memory DB and initialize tables from schema.sql
        self.conn = db_manager.get_connection(":memory:")
        db_manager.init_db(db_path=":memory:", schema_path=db_manager.SCHEMA_PATH)
        # Re-open on same in-memory name if needed, or pass conn directly:
        self.conn.executescript(db_manager.SCHEMA_PATH.read_text(encoding="utf-8"))

    def tearDown(self):
        self.conn.close()

    def test_insert_fetch_and_audit(self):
        affected = db_manager.execute(
            """
            INSERT INTO items (
                item_id, name, category, quantity_total, quantity_available,
                created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "ITM-001",
                "Digital Oscilloscope",
                "Lab Equipment",
                4,
                4,
                "2026-11-28T00:00:00Z",
                "2026-11-28T00:00:00Z",
            ),
            conn=self.conn,
        )
        self.assertEqual(affected, 1)

        item = db_manager.fetch_one(
            "SELECT * FROM items WHERE item_id = ?",
            ("ITM-001",),
            conn=self.conn,
        )
        self.assertIsNotNone(item)
        self.assertEqual(item["name"], "Digital Oscilloscope")
        self.assertEqual(item["quantity_available"], 4)

        db_manager.record_audit(
            actor="member4",
            action="TEST_ADD_ITEM",
            details="Inserted ITM-001",
            conn=self.conn,
        )
        logs = db_manager.fetch_all(
            "SELECT * FROM audit_log",
            conn=self.conn,
        )
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["action"], "TEST_ADD_ITEM")


if __name__ == "__main__":
    unittest.main()