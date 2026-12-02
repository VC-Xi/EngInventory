import time
import unittest

from src.dsa.hash_table import HashTable

#test hash table
class TestHashTable(unittest.TestCase):
    def test_insert_get_and_update(self) -> None:
        ht = HashTable()
        ht.insert("EQ-1001", {"name": "Keyboard", "qty": 4})
        ht.insert("EQ-1002", {"name": "Mouse", "qty": 10})

        self.assertEqual(len(ht), 2)
        self.assertEqual(ht.get("EQ-1001")["name"], "Keyboard")
        self.assertEqual(ht["EQ-1002"]["qty"], 10)
        self.assertIsNone(ht.get("EQ-9999"))
        self.assertEqual(ht.get("EQ-9999", "MISSING"), "MISSING")

        ht.insert("EQ-1001", {"name": "Keyboard", "qty": 3})
        self.assertEqual(len(ht), 2)
        self.assertEqual(ht.get("EQ-1001")["qty"], 3)

    def test_contains_and_delete(self) -> None:
        ht = HashTable()
        ht.insert("SN-01", "Monitor")
        ht.insert("SN-02", "Printer")

        self.assertTrue(ht.contains("SN-01"))
        self.assertIn("SN-02", ht)
        self.assertFalse(ht.contains("SN-99"))

        self.assertTrue(ht.delete("SN-01"))
        self.assertEqual(len(ht), 1)
        self.assertFalse(ht.contains("SN-01"))

    def test_collisions_and_5000_item_scale(self) -> None:
        ht = HashTable(capacity=2)
        for i in range(5500):
            ht.insert(f"EQ-{i:05d}", f"Resistor #{i}")

        self.assertEqual(len(ht), 5500)
        self.assertLessEqual(ht.size / ht.capacity, 0.75)

        start = time.perf_counter()
        for i in range(5500):
            self.assertEqual(ht.get(f"EQ-{i:05d}"), f"Resistor #{i}")
        elapsed_ms = (time.perf_counter() - start) * 1000
        self.assertLess(elapsed_ms, 100.0)

    def test_boundary_empty_and_clear(self) -> None:
        ht = HashTable()
        self.assertEqual(len(ht), 0)
        self.assertFalse(ht.contains("EQ-1"))

        ht.insert("EQ-1", "Capacitor")
        ht.clear()
        self.assertEqual(len(ht), 0)
        self.assertIsNone(ht.get("EQ-1"))

    def test_error_cases(self) -> None:
        with self.assertRaises(ValueError):
            HashTable(capacity=0)

        ht = HashTable()
        with self.assertRaises(ValueError):
            ht.insert("", "Blank")
        with self.assertRaises(ValueError):
            ht.get("   ")
        with self.assertRaises(KeyError):
            ht.delete("MISSING-ID")
        with self.assertRaises(KeyError):
            _ = ht["MISSING-ID"]


if __name__ == "__main__":
    unittest.main(verbosity=2)