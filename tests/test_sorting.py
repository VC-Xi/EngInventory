import unittest

from src.dsa.sorting import merge_sort


class TestMergeSort(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(merge_sort([3, 1, 2]), [1, 2, 3])

    def test_empty_and_one(self):
        self.assertEqual(merge_sort([]), [])
        self.assertEqual(merge_sort([7]), [7])

    def test_original_not_changed(self):
        numbers = [2, 1]
        merge_sort(numbers)
        self.assertEqual(numbers, [2, 1])

    def test_key_and_stable(self):
        items = [("Wire", 2), ("Drill", 1), ("Meter", 2)]
        result = merge_sort(items, lambda item: item[1])
        self.assertEqual(result, [("Drill", 1), ("Wire", 2), ("Meter", 2)])

    def test_mixed_types(self):
        with self.assertRaises(TypeError):
            merge_sort([1, "a"])


if __name__ == "__main__":
    unittest.main()