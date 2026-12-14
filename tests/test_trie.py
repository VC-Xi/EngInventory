import time
import unittest

from src.dsa.trie import Trie

#test trie
class TestTrie(unittest.TestCase):
    def test_insert_and_search_prefix(self) -> None:
        trie = Trie()
        trie.insert("Monitor Dell", "EQ-02")
        trie.insert("Monitor Asus", "EQ-01")
        trie.insert("Wireless Mouse", "EQ-03")

        self.assertEqual(len(trie), 3)
        self.assertEqual(
            trie.search_prefix("mon"),
            ["Monitor Asus", "Monitor Dell"],
        )
        self.assertEqual(trie.search_prefix("Printer"), [])

    def test_duplicate_names_and_shared_prefixes(self) -> None:
        trie = Trie()
        trie.insert("Keyboard", "EQ-10")
        trie.insert("Keyboard", "EQ-11")
        trie.insert("Keyboard Mechanical", "EQ-12")

        self.assertEqual(len(trie), 2)
        self.assertEqual(
            trie.search_prefix_with_ids("keyboard"),
            [("Keyboard", ["EQ-10", "EQ-11"]), ("Keyboard Mechanical", ["EQ-12"])],
        )

        trie.remove("Keyboard", item_id="EQ-10")
        self.assertTrue(trie.contains("Keyboard"))

        trie.remove("Keyboard", item_id="EQ-11")
        self.assertFalse(trie.contains("Keyboard"))
        self.assertTrue("Keyboard Mechanical" in trie)

    def test_boundary_empty_limit_and_5000_scale(self) -> None:
        trie = Trie()
        self.assertEqual(len(trie), 0)
        self.assertEqual(trie.search_prefix("any"), [])

        for i in range(5500):
            trie.insert(f"Resistor-{i:05d}", f"EQ-{i:05d}")

        self.assertEqual(len(trie), 5500)
        self.assertEqual(len(trie.search_prefix("resistor", limit=5)), 5)

        start = time.perf_counter()
        matches = trie.search_prefix("Resistor-025")
        elapsed_ms = (time.perf_counter() - start) * 1000
        self.assertEqual(len(matches), 100)
        self.assertLess(elapsed_ms, 100.0)

        trie.clear()
        self.assertEqual(len(trie), 0)

    def test_error_cases(self) -> None:
        trie = Trie()
        trie.insert("Capacitor Kit", "EQ-50")

        with self.assertRaises(ValueError):
            trie.insert("")
        with self.assertRaises(ValueError):
            trie.search_prefix("cap", limit=0)
        with self.assertRaises(KeyError):
            trie.remove("Capacitor")
        with self.assertRaises(KeyError):
            trie.remove("Capacitor Kit", item_id="WRONG-ID")


if __name__ == "__main__":
    unittest.main(verbosity=2)