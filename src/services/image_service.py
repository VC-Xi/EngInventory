import secrets
import shutil
from pathlib import Path
from typing import Optional, Tuple

from PIL import Image

from src.db.db_manager import APP_DIR, ensure_app_dirs

IMAGES_DIR = APP_DIR / "images"
THUMBNAILS_DIR = APP_DIR / "thumbnails"
MAX_SIZE = 2 * 1024 * 1024


def save_equipment_image(source_path: str, item_id: str) -> str:
    source = Path(source_path)
    extension = source.suffix.lower()

    if not source.is_file():
        raise ValueError("Image file not found.")
    if extension not in [".jpg", ".jpeg", ".png"]:
        raise ValueError("Only JPG and PNG files are allowed.")
    if source.stat().st_size > MAX_SIZE:
        raise ValueError("Image must not exceed 2 MB.")

    ensure_app_dirs()
    filename = f"{item_id}_{secrets.token_hex(4)}{extension}"

    try:
        with Image.open(source) as image:
            if image.format not in ["JPEG", "PNG"]:
                raise ValueError("Invalid image file.")
            image.thumbnail((120, 120))
            image.save(THUMBNAILS_DIR / filename)
    except OSError:
        raise ValueError("Invalid image file.")

    shutil.copy(source, IMAGES_DIR / filename)
    return filename


def delete_equipment_image(filename: Optional[str]) -> None:
    if filename:
        (IMAGES_DIR / filename).unlink(missing_ok=True)
        (THUMBNAILS_DIR / filename).unlink(missing_ok=True)


def get_image_paths(filename: Optional[str]) -> Tuple[Optional[Path], Optional[Path]]:
    if not filename:
        return None, None
    return IMAGES_DIR / filename, THUMBNAILS_DIR / filename