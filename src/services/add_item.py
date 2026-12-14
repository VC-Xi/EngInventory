"""Backend service for generating item IDs, checking inputs, and adding items."""

from typing import Callable, List, Optional

from src.dsa.avl_tree import AVLTree
from src.models.entities import Item
from src.services.image_service import save_equipment_image


def generate_id(items_list: List[Item]) -> str:
    """Looks for the highest ID and returns the next one.
    Time: O(n).
    """
    highest = 0
    for item in items_list:
        highest = max(highest, int(item.item_id[3:]))
    return f"EQ-{highest + 1:04d}"


def add_item(
    avl_tree: AVLTree,
    items_list: List[Item],
    name: str,
    category: str,
    manufacturer: str,
    model: str,
    serial: str,
    quantity: int,
    location: str,
    condition: str,
    image_path: Optional[str] = None,
    item_id: Optional[str] = None,
    on_item_added: Optional[Callable[[Item], None]] = None,
) -> Item:
    """Checks the inputs, saves the optional image, then adds the new item.
    Time: O(n + m), n is the number of items and m is the image size.
    """
    name = name.strip()
    category = category.strip()
    manufacturer = manufacturer.strip()
    model = model.strip()
    serial = serial.strip()
    location = location.strip()

    if not all([name, category, manufacturer, model, serial, location]):
        raise ValueError("Please fill in all fields.")
    if quantity < 1:
        raise ValueError("Quantity must be at least 1.")
    if condition not in ["Good", "Damaged", "Lost"]:
        raise ValueError("Condition must be Good, Damaged, or Lost.")

    for item in items_list:
        if (item.serial_no or "").lower() == serial.lower():
            raise ValueError("Serial number already exists.")

    item_id = item_id or generate_id(items_list)
    filename = save_equipment_image(image_path, item_id) if image_path else None

    item = Item(
        item_id=item_id, name=name, category=category,
        quantity_total=quantity, quantity_available=quantity,
        manufacturer=manufacturer, model=model, serial_no=serial,
        location=location, condition=condition,
        image_path=filename, thumbnail_path=filename,
    )
    items_list.append(item)
    avl_tree.insert(item, key=item.name.lower())
    if on_item_added:
        on_item_added(item)
    return item