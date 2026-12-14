import logging
from typing import Iterable, List, Optional

from src.dsa.avl_tree import AVLTree
from src.dsa.hash_table import HashTable
from src.dsa.sorting import merge_sort
from src.dsa.trie import Trie
from src.models.entities import Item
from typing import Any


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).strip().split())


def _matches_category(item: Any, selected_category: Optional[str]) -> bool:
    if not selected_category:
        return True
    item_cat = _clean_text(
        item.get("category") if isinstance(item, dict) else getattr(item, "category", "")
    ).lower()
    return item_cat == selected_category.strip().lower()

logger = logging.getLogger(__name__)

SORT_BY_NAME = "name"
SORT_BY_CATEGORY = "category"

def _category_key(item: Item) -> str:
    return item.category.lower()


def _text_key(text: str) -> str:
    return text.lower()


class InventorySearch:

    def __init__(self, avl_tree: AVLTree, items: Iterable[Item] = ()) -> None:
        self.avl_tree = avl_tree
        self.id_table = HashTable()   # Item ID -> Item
        self.name_trie = Trie()       # item name -> Item IDs
        self._categories: List[str] = []
        self._by_name: Optional[List[Item]] = None
        self._by_category: Optional[List[Item]] = None
        for item in items:
            self._index(item)

    def _index(self, item: Item) -> None:
        self.id_table.insert(item.item_id, item)
        self.name_trie.insert(item.name, item.item_id)

        category = item.category.strip()
        if category:
            known = [name.lower() for name in self._categories]
            if category.lower() not in known:
                self._categories.append(category)

    def add_item(self, item: Item) -> None:
        self._index(item)
        self.invalidate()

    def invalidate(self) -> None:
        self._by_name = None
        self._by_category = None

    def categories(self) -> List[str]:
        return merge_sort(self._categories, _text_key)

    def sorted_items(self, sort_by: str = SORT_BY_NAME) -> List[Item]:
        if self._by_name is None:
            self._by_name = self.avl_tree.in_order_traversal()
            if len(self._by_name) != len(self.id_table):
                logger.warning(
                    "AVL tree holds %d items but the search index holds %d. "
                    "Every item must be inserted into the AVL tree too.",
                    len(self._by_name), len(self.id_table),
                )

        if sort_by == SORT_BY_CATEGORY:
            if self._by_category is None:
                # Merge sort is stable, so names stay A-Z inside each category.
                self._by_category = merge_sort(self._by_name, _category_key)
            return self._by_category
        return self._by_name

    def _lookup(self, text: str) -> List[Item]:
        item = self.id_table.get(text.upper())
        if item is not None:
            return [item]

        results: List[Item] = []
        for _name, item_ids in self.name_trie.search_prefix_with_ids(text):
            for item_id in item_ids:
                found = self.id_table.get(item_id)
                if found is not None:
                    results.append(found)
        return results

    @staticmethod
    def _filter_category(items: List[Item], category: Optional[str]) -> List[Item]:

        if not category:
            return items
        wanted = category.lower()
        return [item for item in items if item.category.lower() == wanted]

    def search(
        self,
        text: str,
        category: Optional[str] = None,
        sort_by: str = SORT_BY_NAME,
    ) -> List[Item]:

        text = text.strip()

        if not text:
            return self._filter_category(self.sorted_items(sort_by), category)

        results = self._filter_category(self._lookup(text), category)
        if sort_by == SORT_BY_CATEGORY:
            results = merge_sort(results, _category_key)
        return results