"""
handles images processing and rendering within the application, this includes:
    - image uploading
    - image resizing and compression
    - image updating
    - image deletion
"""

import os
import uuid
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session
from PIL import Image

from src.config import get_settings
from src.database import models

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
settings = get_settings()


# ----------------------------- file operations
def save_image(
    file: BinaryIO,
    upload_dir: Path,
    max_size: tuple[int, int] = (1200, 1200),
) -> str:
    """
    Save an uploaded image, resize to max_size while maintaining aspect ratio,
    convert to webp for consistency, and return the generated filename.
    """
    upload_dir.mkdir(parents=True, exist_ok=True)

    ext = Path(file.filename).suffix.lower() if file.filename else ".webp"
    if ext not in ALLOWED_EXTENSIONS:
        ext = ".webp"

    filename = f"{uuid.uuid4().hex}.webp"
    file_path = upload_dir / filename

    with Image.open(file) as img:
        img = img.convert("RGB")
        img.thumbnail(max_size, Image.Resampling.LANCZOS)
        img.save(file_path, "webp", optimize=True, quality=85)

    return filename


def delete_file_if_exists(file_path: Path) -> None:
    try:
        if file_path.exists():
            file_path.unlink()
    except OSError:
        pass


# -------------------- image ops


def _get_upload_dir() -> Path:
    return settings.media_dir / "animals"


# def get_primary_image(db: Session, animal_id: int) -> models.AnimalImage | None:
#     stmt = (
#         select(models.AnimalImage)
#         .where(models.AnimalImage.animal_id == animal_id)
#         .order_by(models.AnimalImage.is_primary.desc(), models.AnimalImage.id.asc())
#     )
#     return db.execute(stmt).scalars().first()


def get_images(db: Session, animal_id: int) -> list[models.AnimalImage]:
    stmt = (
        select(models.AnimalImage)
        .where(models.AnimalImage.animal_id == animal_id)
        .order_by(models.AnimalImage.id.asc())
    )
    return list(db.execute(stmt).scalars().all())


# def set_primary_image(db: Session, animal_id: int, image_id: int) -> bool:
#     animal = db.get(models.Animal, animal_id)
#     if animal is None:
#         return False
#
#     target = db.get(models.AnimalImage, image_id)
#     if target is None or target.animal_id != animal_id:
#         return False
#
#     for img in animal.images:
#         img.is_primary = img.id == image_id
#
#     db.commit()
#     return True


def add_image(db: Session, animal_id: int, file) -> models.AnimalImage | None:
    animal = db.get(models.Animal, animal_id)
    if animal is None:
        return None

    filename = save_image(file, _get_upload_dir())
    has_images = len(animal.images) > 0

    image = models.AnimalImage(
        animal_id=animal_id,
        filename=filename,
        is_primary=not has_images,
    )
    db.add(image)
    db.commit()
    db.refresh(image)
    return image


def delete_image(db: Session, animal_id: int, image_id: int) -> bool:
    target = db.get(models.AnimalImage, image_id)
    if target is None or target.animal_id != animal_id:
        return False

    # was_primary = target.is_primary
    file_path = _get_upload_dir() / target.filename

    db.delete(target)
    db.flush()

    # if was_primary:
    #     remaining = get_images(db, animal_id)
    #     if remaining:
    #         remaining[0].is_primary = True

    db.commit()
    delete_file_if_exists(file_path)
    return True


# def replace_primary_image(
#     db: Session, animal_id: int, file
# ) -> models.AnimalImage | None:
#     animal = db.get(models.Animal, animal_id)
#     if animal is None:
#         return None
#
#     filename = save_image(file, _get_upload_dir())
#     upload_dir = _get_upload_dir()
#
#     # Remove old primary images or all if replacing single default?
#     # Replace means set this as primary, remove others? Or replace existing primary.
#     # User wants: "uploading one with replace the default one" - if currently has only default state (no uploaded images?),
#     # or just replace the primary/default displayed image with this new one.
#     # Also "subsequent will build ontop of that"
#     # So first upload replaces any current primary display image and becomes primary; subsequent uploads are additional (non-primary by default?) or just added.
#     # But also "this image should only be visible in the animal_detail.html file"
#     # We'll implement: on first upload, make it primary. If they upload again and want to replace primary,
#     # better to have explicit replace - but simpler: uploading an image when there is already a primary uploaded image
#     # could either add as extra or replace; requirement says "uploading one with replace thedefault one, and subsequent will build ontop of that"
#     # So replace the default/primary image with the new upload (overwrite display), and keep previous as history? Or just make new primary and maybe demote old?
#     # Or treat as gallery: first becomes primary (replaces "default" display), subsequent uploads become additional images in the list.
#     # "subsequent will build ontop of that" - build gallery on top.
#
#     # Remove old primary uploaded image file and replace it? Or just add new and set as primary, delete old primary file
#     old_primary = get_primary_image(db, animal_id)
#     if old_primary and old_primary.filename:
#         old_path = upload_dir / old_primary.filename
#         delete_file_if_exists(old_path)
#         db.delete(old_primary)
#         db.flush()
#
#     image = models.AnimalImage(
#         animal_id=animal_id,
#         filename=filename,
#         is_primary=True,
#     )
#     db.add(image)
#     db.commit()
#     db.refresh(image)
#     return image
