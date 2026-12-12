import time
import unittest

from src.dsa.avl_tree import AVLTree
from src.models.entities import Item
from src.services.search_service import (
    InventorySearch, SORT_BY_CATEGORY, SORT_BY_NAME,
)


def make_item(item_id: str, name: str, category: str = "Multimeter") -> Item:
    return Item(item_id=item_id, name=name, category=category,
                quantity_total=3, quantity_available=3)


def make_index(items: list) -> InventorySearch:
    tree = AVLTree()
    for item in items:
        tree.insert(item, key=item.name.lower())
    return InventorySearch(tree, items)


def names(items: list) -> list:
    return [item.name for item in items]


class TestInventorySearch(unittest.TestCase):
    def test_exact_item_id_lookup(self) -> None:
        index = make_index([make_item("EQ-0001", "Monitor"),
                            make_item("EQ-0002", "Mouse")])

        self.assertEqual(names(index.search("EQ-0002")), ["Mouse"])
        self.assertEqual(names(index.search("eq-0002")), ["Mouse"])
        self.assertEqual(names(index.search("  EQ-0001  ")), ["Monitor"])
        self.assertEqual(index.search("EQ-9999"), [])

    def test_name_prefix_is_case_insensitive_and_sorted(self) -> None:
        index = make_index([make_item("EQ-0001", "Monitor Dell"),
                            make_item("EQ-0002", "Monitor Asus"),
                            make_item("EQ-0003", "Wireless Mouse")])

        self.assertEqual(names(index.search("mon")),
                         ["Monitor Asus", "Monitor Dell"])
        self.assertEqual(names(index.search("MONITOR D")), ["Monitor Dell"])
        self.assertEqual(index.search("mouse"), [])   # prefix only, not substring
        self.assertEqual(index.search("xyz"), [])

    def test_same_name_returns_every_item(self) -> None:
        index = make_index([make_item("EQ-0001", "Keyboard"),
                            make_item("EQ-0002", "Keyboard")])
        self.assertEqual(len(index.search("key")), 2)

    def test_empty_text_lists_everything_a_to_z(self) -> None:
        index = make_index([make_item("EQ-0001", "Wire"),
                            make_item("EQ-0002", "Drill"),
                            make_item("EQ-0003", "Meter")])
        self.assertEqual(names(index.search("")), ["Drill", "Meter", "Wire"])
        self.assertEqual(names(index.search("   ")), ["Drill", "Meter", "Wire"])

    def test_category_filter(self) -> None:
        index = make_index([make_item("EQ-0001", "Digital Meter", "Multimeter"),
                            make_item("EQ-0002", "Digital Scope", "Oscilloscope"),
                            make_item("EQ-0003", "Analog Meter", "Multimeter")])

        self.assertEqual(names(index.search("", "Multimeter")),
                         ["Analog Meter", "Digital Meter"])
        self.assertEqual(names(index.search("digital", "oscilloscope")),
                         ["Digital Scope"])
        self.assertEqual(index.search("digital", "Hand Tools"), [])

    def test_sort_by_category_keeps_names_a_to_z_inside_a_category(self) -> None:
        index = make_index([make_item("EQ-0001", "Zebra Meter", "B Tools"),
                            make_item("EQ-0002", "Apple Meter", "B Tools"),
                            make_item("EQ-0003", "Mango Meter", "A Tools")])

        self.assertEqual(names(index.search("", sort_by=SORT_BY_CATEGORY)),
                         ["Mango Meter", "Apple Meter", "Zebra Meter"])
        self.assertEqual(names(index.search("", sort_by=SORT_BY_NAME)),
                         ["Apple Meter", "Mango Meter", "Zebra Meter"])
        self.assertEqual(names(index.search("a", sort_by=SORT_BY_CATEGORY)),
                         ["Apple Meter"])

    def test_add_item_becomes_searchable(self) -> None:
        tree = AVLTree()
        index = InventorySearch(tree, [])
        self.assertEqual(index.search(""), [])

        item = make_item("EQ-0001", "Soldering Iron", "Hand Tools")
        tree.insert(item, key=item.name.lower())
        index.add_item(item)

        self.assertEqual(names(index.search("sold")), ["Soldering Iron"])
        self.assertEqual(names(index.search("EQ-0001")), ["Soldering Iron"])
        self.assertEqual(names(index.search("")), ["Soldering Iron"])
        self.assertEqual(index.categories(), ["Hand Tools"])

    def test_categories_are_unique_and_sorted(self) -> None:
        index = make_index([make_item("EQ-0001", "A", "Oscilloscope"),
                            make_item("EQ-0002", "B", "hand tools"),
                            make_item("EQ-0003", "C", "Hand Tools"),
                            make_item("EQ-0004", "D", "Multimeter")])
        self.assertEqual(index.categories(),
                         ["hand tools", "Multimeter", "Oscilloscope"])

    def test_5000_items_search_under_100_ms(self) -> None:
        categories = ["Multimeter", "Oscilloscope", "Hand Tools", "Power Supply"]
        items = [make_item(f"EQ-{i:04d}", f"Resistor {i:05d}", categories[i % 4])
                 for i in range(1, 5501)]
        index = make_index(items)

        queries = [
            ("EQ-2500", None, SORT_BY_NAME),          # exact ID (hash table)
            ("resistor 025", None, SORT_BY_NAME),     # prefix (trie), 100 hits
            ("resistor", "Hand Tools", SORT_BY_NAME), # prefix + category
            ("", None, SORT_BY_NAME),                 # full A-Z listing (first build)
            ("", None, SORT_BY_CATEGORY),             # full category listing (first build)
        ]
        for text, category, sort_by in queries:
            start = time.perf_counter()
            index.search(text, category, sort_by)
            elapsed_ms = (time.perf_counter() - start) * 1000
            self.assertLess(elapsed_ms, 100.0, f"slow query: {text!r} {category!r}")

        self.assertEqual(len(index.search("resistor 025")), 100)
        self.assertEqual(len(index.search("", "Hand Tools")), 1375)


if __name__ == "__main__":
    unittest.main(verbosity=2)