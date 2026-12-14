import shutil
from datetime import datetime, timezone
from pathlib import Path
from PIL import Image

from src.db.db_manager import APP_DIR, DB_PATH, ensure_app_dirs, execute, fetch_one

SEED_IMAGES_DIR = Path(__file__).resolve().parents[2] / "assets" / "seed_images"


def _resolve_seed_image_file(image_name: str | None) -> Path | None:
    if not image_name:
        return None

    candidate = SEED_IMAGES_DIR / image_name
    if candidate.is_file():
        return candidate

    for ext in (".png", ".jpg", ".jpeg", ".PNG", ".JPG", ".JPEG"):
        with_ext = SEED_IMAGES_DIR / f"{image_name}{ext}"
        if with_ext.is_file():
            return with_ext

    return None


def _install_seed_image(image_name: str | None, item_id: str) -> str | None:
    src = _resolve_seed_image_file(image_name)
    if src is None:
        return None

    ensure_app_dirs()
    dest_filename = f"seed_{item_id}_{src.name}"
    images_dir = APP_DIR / "images"
    thumbs_dir = APP_DIR / "thumbnails"

    dest_full = images_dir / dest_filename
    dest_thumb = thumbs_dir / dest_filename

    if not dest_full.exists():
        shutil.copy2(src, dest_full)

    if not dest_thumb.exists():
        with Image.open(dest_full) as img:
            img.thumbnail((120, 120))
            img.save(dest_thumb)

    return dest_filename


def seed_default_items(db_path: str | Path = DB_PATH) -> None:
    """Insert default catalog items once without overwriting later user changes."""
    now = datetime.now(timezone.utc).isoformat()

    default_items = [
        {
            "item_id": "EQ-0001",
            "name": "Anti-Static Wrist Strap",
            "category": "ESD Protection",
            "manufacturer": "StarTech",
            "model": "ESD-WRIST-STRAP",
            "serial_no": "SN-ESD-0001",
            "quantity_total": 5,
            "location": "Cabinet B1",
            "condition": "Good",
            "date_acquired": "2025-04-15",
            "seed_image": "image-0005",
        },
        {
            "item_id": "EQ-0002",
            "name": "Anti-Static Mat",
            "category": "ESD Protection",
            "manufacturer": "Multicomp Pro",
            "model": "082-0034F3",
            "serial_no": "SN-ESD-0002",
            "quantity_total": 2,
            "location": "Cabinet B1",
            "condition": "Good",
            "date_acquired": "2025-04-15",
            "seed_image": "image-0006",
        },
        {
            "item_id": "EQ-0003",
            "name": "Precision Screwdriver Set",
            "category": "Hand Tools",
            "manufacturer": "Tolsen",
            "model": "20047",
            "serial_no": "SN-TOOL-0510",
            "quantity_total": 9,
            "location": "3102 - Cabinet A2",
            "condition": "Good",
            "date_acquired": "2026-01-03",
            "seed_image": "image-0007",
        },
        {
            "item_id": "EQ-0004",
            "name": "Cable Tester",
            "category": "Hand Tools",
            "manufacturer": "RS Pro",
            "model": "RS PRO 2670 Network Cable Tester",
            "serial_no": "SN-TOOL-0802",
            "quantity_total": 5,
            "location": "3102 - Cabinet B2",
            "condition": "Good",
            "date_acquired": "2026-10-05",
            "seed_image": "image-0004",
        },
        {
            "item_id": "EQ-0005",
            "name": "Air Blower",
            "category": "Maintenance & Consumables",
            "manufacturer": "WolfBox",
            "model": "MF 50",
            "serial_no": "SN-MAINT-0010",
            "quantity_total": 2,
            "location": "3102 - Cabinet B2",
            "condition": "Good",
            "date_acquired": "2021-10-07",
            "seed_image": "image-0002",
        },
        {
            "item_id": "EQ-0006",
            "name": "Thermal Paste",
            "category": "Maintenance & Consumables",
            "manufacturer": "ARCTIC",
            "model": "MX 4",
            "serial_no": "SN-MAINT-0028",
            "quantity_total": 5,
            "location": "3102 - Cabinet A2",
            "condition": "Good",
            "date_acquired": "2026-05-20",
            "seed_image": "image-0001",
        },
        {
            "item_id": "EQ-0007",
            "name": "Power Supply Unit Tester",
            "category": "Diagnostic & Testing Tools",
            "manufacturer": "Thermaltake",
            "model": "Dr. Power III",
            "serial_no": "SN-DIAG-0676",
            "quantity_total": 5,
            "location": "3102 - Cabinet A2",
            "condition": "Good",
            "date_acquired": "2025-09-15",
            "seed_image": "image-0003",
        },
        {
            "item_id": "EQ-0008",
            "name": "Power-On Self-Test (POST) Diagnostic Card",
            "category": "Diagnostic & Testing Tools",
            "manufacturer": "Kingwin",
            "model": "KPCI-01",
            "serial_no": "SN-DIAG-1225",
            "quantity_total": 7,
            "location": "3102 - Cabinet A1",
            "condition": "Good",
            "date_acquired": "2026-11-28",
            "seed_image": "image-0008",
        },
    ]

    for entry in default_items:
        item_id = entry["item_id"]
        qty = int(entry["quantity_total"])
        avail = qty if entry["condition"] == "Good" else 0
        created_ts = f"{entry['date_acquired']}T00:00:00+00:00" if entry.get("date_acquired") else now

        existing = fetch_one(
            "SELECT item_id, image_path, thumbnail_path FROM items WHERE item_id = ?",
            (item_id,),
            db_path=db_path,
        )

        if existing:
            saved_img = existing["image_path"] or _install_seed_image(entry.get("seed_image"), item_id)
            saved_thumb = existing["thumbnail_path"] or saved_img
            execute(
                """
                UPDATE items
                SET name = ?,
                    category = ?,
                    manufacturer = ?,
                    model = ?,
                    serial_no = ?,
                    location = ?,
                    condition = ?,
                    image_path = ?,
                    thumbnail_path = ?,
                    updated_at = ?
                WHERE item_id = ?
                """,
                (
                    entry["name"],
                    entry["category"],
                    entry["manufacturer"],
                    entry["model"],
                    entry["serial_no"],
                    entry["location"],
                    entry["condition"],
                    saved_img,
                    saved_thumb,
                    now,
                    item_id,
                ),
                db_path=db_path,
            )
            continue

        saved_img = _install_seed_image(entry.get("seed_image"), item_id)
        execute(
            """
            INSERT OR IGNORE INTO items (
                item_id, name, category, manufacturer, model, serial_no,
                quantity_total, quantity_available, location, condition,
                image_path, thumbnail_path, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item_id,
                entry["name"],
                entry["category"],
                entry["manufacturer"],
                entry["model"],
                entry["serial_no"],
                qty,
                avail,
                entry["location"],
                entry["condition"],
                saved_img,
                saved_img,
                created_ts,
                now,
            ),
            db_path=db_path,
        )