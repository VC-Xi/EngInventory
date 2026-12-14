from pathlib import Path
from typing import List

from src.db.db_manager import DB_PATH, fetch_all
from src.dsa.avl_tree import AVLTree
from src.dsa.hash_table import HashTable
from src.dsa.trie import Trie
from src.models.entities import Item


def _row_to_item(row: dict) -> Item:
    return Item(
        item_id=row["item_id"],
        name=row["name"],
        category=row["category"],
        quantity_total=int(row["quantity_total"]),
        quantity_available=int(row["quantity_available"]),
        manufacturer=row.get("manufacturer") or "",
        model=row.get("model") or "",
        serial_no=row.get("serial_no"),
        location=row.get("location") or "",
        condition=row.get("condition") or "Good",
        image_path=row.get("image_path"),
        thumbnail_path=row.get("thumbnail_path") or row.get("image_path"),
        created_at=row.get("created_at") or "",
        updated_at=row.get("updated_at") or "",
    )


def load_items_into_dsas(
    items_list: List[Item],
    items_avl: AVLTree,
    name_trie: Trie,
    items_by_id: HashTable,
    db_path: str | Path = DB_PATH,
) -> List[Item]:
    rows = fetch_all(
        """
        SELECT
            item_id,
            name,
            category,
            manufacturer,
            model,
            serial_no,
            quantity_total,
            quantity_available,
            location,
            condition,
            image_path,
            thumbnail_path,
            created_at,
            updated_at
        FROM items
        ORDER BY name ASC
        """,
        db_path=db_path,
    )

    items_list.clear()
    items_by_id.clear()
    name_trie.clear()
    if hasattr(items_avl, "clear") and callable(items_avl.clear):
        items_avl.clear()
    else:
        items_avl.root = None

    for row in rows:
        item = _row_to_item(row)
        items_list.append(item)
        items_by_id.insert(item.item_id, item)
        items_avl.insert(item, key=item.name.lower())
        if item.name:
            name_trie.insert(item.name, item.item_id)

    return items_list