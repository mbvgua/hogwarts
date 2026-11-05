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

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool
from PIL import Image, ImageOps
import boto3
from botocore.config import Config as BotoConfig

from src.config import get_settings
from src.database import models

settings = get_settings()

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
#: the folders inside the bucket that images are grouped under
PROFILE_PICS_PREFIX = "profiles"
ANIMAL_PICS_PREFIX = "animals"


def _get_s3_client():
    """
    pass in our aws s3 credentials is they exist. connetc to Neon DB Object
    storage using its S3-compatible API.
    """
    return boto3.client(
        "s3",
        region_name=settings.aws_region,
        aws_access_key_id=(
            settings.aws_access_key_id.get_secret_value()
            if settings.aws_access_key_id
            else None
        ),
        aws_secret_access_key=(
            settings.aws_secret_access_key.get_secret_value()
            if settings.aws_secret_access_key
            else None
        ),
        endpoint_url=(
            settings.aws_endpoint_url_s3.get_secret_value()
            if settings.aws_endpoint_url_s3
            else None
        ),
        # Neon s3 compatability
        config=BotoConfig(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
        ),
    )


def _process_image(content: bytes) -> tuple[bytes, str]:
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

        # give unique filename(prevents filename collisions)
        filename = f"{uid().hex}.webp"

        # save to in memory output object
        output = BytesIO()
        img.save(output, "webp", quality=85, optimize=True)
        output.seek(0)  # return tofirst byte allowing for reads

    return output.read(), filename


def _upload_to_s3(filebytes: bytes, key: str) -> None:
    """
    upload an image to s3 bucket
    """
    s3 = _get_s3_client()
    s3.upload_fileobj(
        BytesIO(filebytes),
        settings.aws_bucket_name,
        key,
        ExtraArgs={"ContentType": "image/webp"},
    )


def _delete_from_s3(key: str) -> None:
    """
    deletes an image from the s3 bucket
    """
    s3 = _get_s3_client()

    try:
        s3.delete_object(
            Bucket=settings.aws_bucket_name,
            Key=key,
        )
    except Exception as e:
        # some logging here
        print(f"An error occurred: {e}")


def get_image_url(filename: str, prefix: str) -> str:
    endpoint = (
        settings.aws_endpoint_url_s3.get_secret_value()
        if settings.aws_endpoint_url_s3
        else None
    )
    bucket = settings.aws_bucket_name

    return f"{endpoint}/{bucket}/{prefix}/{filename}"


async def upload_profile_image(file_bytes: bytes, filename: str) -> None:
    """
    the _upload_to_s3 function is blocking, hence we run it here async.
    store a new user profile image.
    """
    key = f"{PROFILE_PICS_PREFIX}/{filename}"
    await run_in_threadpool(_upload_to_s3, file_bytes, key)


async def upload_animal_image(file_bytes: bytes, filename: str) -> None:
    """
    the _upload_to_s3 function is blocking, hence we run it here async.

    store a new image for an animal. images are kept as a plain gallery so a
    new upload is simply appended; the most recent one is what the animal
    detail page shows.
    """
    key = f"{ANIMAL_PICS_PREFIX}/{filename}"
    await run_in_threadpool(_upload_to_s3, file_bytes, key)


async def delete_image(filename: str | None) -> None:
    """
    the _delete_from_s3 function is blocking, hence we run it here async.

    the database only stores the bare filename, so we don't know which folder
    it lives in. s3 deletes are idempotent, so we simply remove every candidate
    key (only the one that exists is actually affected).
    """
    if filename is None:
        return

    for prefix in (PROFILE_PICS_PREFIX, ANIMAL_PICS_PREFIX):
        await run_in_threadpool(_delete_from_s3, f"{prefix}/{filename}")


async def get_all_images(db: AsyncSession, animal_id: int) -> list[models.AnimalImage]:
    data = await db.execute(
        select(models.AnimalImage)
        .where(models.AnimalImage.animal_id == animal_id)
        .order_by(models.AnimalImage.created_at.asc())
    )
    data = data.scalars().all()

    return list(data)
