"""
enable users to upload images within our application.
the profile picture will be uploaded usign form-data, processed with
PILLOW(resize, filetype conversion) and saved tothe database with a unique
filename. Handles the following operations:
    - image uploading
    - image resizing and compression
    - image updating
    - image deletion
"""

from io import BytesIO
from uuid import uuid4 as uid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session
from PIL import Image, ImageOps

from src.config import get_settings
from src.database import models

settings = get_settings()

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
PROFILE_PICS_DIR = settings.media_dir / "profiles"
ANIMAL_PICS_DIR = settings.media_dir / "animals"


def _save_image(content: bytes, upload_dir: Path) -> str:
    """
    process image using pillow. If not a valid image, pillow raises the
    Unidentified Image Error. All this performed with a context allows for
    automatic cleanup
    """

    with Image.open(BytesIO(content)) as original:
        # fix orientation issues, moreso for photos taken on phones
        img = ImageOps.exif_transpose(original)

        # resize image
        img = ImageOps.fit(img, (300, 300), method=Image.Resampling.LANCZOS)

        # convert to RGB, avoid things like transparency in JPEGs
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGB")

        # ensure storage locations for pics exist
        PROFILE_PICS_DIR.mkdir(parents=True, exist_ok=True)
        ANIMAL_PICS_DIR.mkdir(parents=True, exist_ok=True)

        # give unique filename(prevents filename collisions) and storage location
        filename = f"{uid().hex}.webp"
        filepath = upload_dir / filename

        img.save(filepath, "webp", quality=85, optimize=True)

    return filename


def delete_image(filename: str | None) -> None:
    """
    delete an image if it exists
    """
    if filename is None:
        return

    # List the potential paths where the image might be stored
    candidate_paths = [
        PROFILE_PICS_DIR / filename,
        ANIMAL_PICS_DIR / filename,
    ]

    for filepath in candidate_paths:
        try:
            if filepath.exists() and filepath.is_file():
                filepath.unlink()
                break  # Stop once the file is successfully found and deleted
        except OSError:
            pass


def get_all_images(db: Session, animal_id: int) -> list[models.AnimalImage]:
    data = (
        db.execute(
            select(models.AnimalImage)
            .where(models.AnimalImage.animal_id == animal_id)
            .order_by(models.AnimalImage.created_at.asc())
        )
        .scalars()
        .all()
    )
    return list(data)


def add_user_image(db: Session, user_id: int, content: bytes) -> models.User | None:
    """
    store a new user profile image. returns None if the animal does not exist.
    """
    user = db.get(models.User, user_id)
    if user is None:
        return None

    image_file = _save_image(content, PROFILE_PICS_DIR)

    image = models.User(user_id=user_id, image_file=image_file)
    db.add(image)
    db.commit()
    db.refresh(image)
    return image


def add_animal_image(
    db: Session, animal_id: int, content: bytes
) -> models.AnimalImage | None:
    """
    store a new image for an animal. images are kept as a plain gallery so a
    new upload is simply appended; the most recent one is what the animal
    detail page shows. returns None if the animal does not exist.
    """
    animal = db.get(models.Animal, animal_id)
    if animal is None:
        return None

    filename = _save_image(content, ANIMAL_PICS_DIR)

    image = models.AnimalImage(animal_id=animal_id, filename=filename)
    db.add(image)
    db.commit()
    db.refresh(image)
    return image
