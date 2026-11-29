import unittest

from src.dsa.avl_tree import AVLTree


def make_tree(numbers):
    tree = AVLTree()
    for number in numbers:
        tree.insert(number)
    return tree


class TestAVLTree(unittest.TestCase):
    def test_insert_sorted(self):
        tree = make_tree([30, 10, 20])
        self.assertEqual(tree.in_order_traversal(), [10, 20, 30])

    def test_rotation(self):
        tree = make_tree([1, 2, 3])
        self.assertEqual(tree.root.key, 2)
        self.assertEqual(tree.root.height, 2)

    def test_delete(self):
        tree = make_tree([2, 1, 3])
        tree.delete(2)
        self.assertEqual(tree.in_order_traversal(), [1, 3])

    def test_range_query(self):
        tree = make_tree([5, 1, 4, 2, 3])
        self.assertEqual(tree.range_query(2, 4), [2, 3, 4])

    def test_empty_tree(self):
        tree = AVLTree()
        tree.delete(1)
        self.assertEqual(tree.in_order_traversal(), [])

    def test_wrong_range(self):
        tree = make_tree([1, 2])
        with self.assertRaises(ValueError):
            tree.range_query(5, 1)


if __name__ == "__main__":
    unittest.main()