"""
animal and herd api: the inventory list, individual profiles and weight
logging.
"""

from typing import Annotated

from PIL import UnidentifiedImageError
from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from botocore.exceptions import ClientError
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.database.config import get_db
from src.database import models
from src.utils.forms import clean_str, parse_optional_date
from src.utils.auth import require_user
from src.utils.dates import format_date
from src.schemas.animals import AnimalSex, AnimalStatus
from src.schemas.audit import AuditAction
from src.services import animal_service
from src.services.access import data_owner_id
from src.services.audit import record_event
from src.utils.images import (
    _process_image,
    delete_image,
    upload_animal_image as store_animal_image,
)
from src.templating import add_flash

router = APIRouter(prefix="/api/animals", tags=["Animals"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[models.User, Depends(require_user)]
settings = get_settings()

PAGE_SIZE = 10  #: how many animals one page of the inventory shows
MAX_WEIGHT_KG = 1000.0


def _parse_status(raw: str | None) -> AnimalStatus:
    try:
        return AnimalStatus((raw or "").strip().lower())
    except ValueError:
        return AnimalStatus.ACTIVE


def _parse_sex(raw: str | None) -> AnimalSex:
    try:
        return AnimalSex((raw or "").strip().lower())
    except ValueError:
        return AnimalSex.UNKNOWN


def _animal_label(animal: models.Animal) -> str:
    """how an animal is named in the history feed."""

    if animal.name:
        return f"{animal.name} ({animal.tag_number})"

    return animal.tag_number


@router.post("/add", response_class=RedirectResponse)
async def add_animal(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    tag_number: Annotated[str, Form()],
    breed: Annotated[str, Form()],
    sex: Annotated[str, Form()],
    name: Annotated[str | None, Form()] = None,
    birth_date: Annotated[str | None, Form()] = None,
    acquisition_date: Annotated[str | None, Form()] = None,
    source: Annotated[str | None, Form()] = None,
    pen: Annotated[str | None, Form()] = None,
    status: Annotated[str, Form()] = "active",
):
    """
    "/api/animals/add" endpoint. adds an animal into the herd
    """
    errors: dict[str, str] = {}

    tag = clean_str(tag_number, 50)
    # tags are unique per farm, not across the whole application
    existing_tag = await db.execute(
        select(models.Animal.id).where(
            models.Animal.owner_id == user.id,
            models.Animal.tag_number == tag,
        )
    )
    existing_tag = existing_tag.scalars().first()

    if not tag:
        errors["tag_number"] = "Tag number is required"
    elif existing_tag:
        errors["tag_number"] = f"Tag {tag} is already in use"

    breed_name = clean_str(breed, 50)
    if not breed_name:
        errors["breed"] = "Breed is required"

    birth = parse_optional_date(birth_date, "birth_date", errors)
    acquired = parse_optional_date(acquisition_date, "acquisition_date", errors)

    if birth and acquired and acquired < birth:
        errors["acquisition_date"] = "Acquisition date cannot precede the birth date"

    if errors:
        add_flash(
            request, "error", "Could not add the animal: " + "; ".join(errors.values())
        )
        return RedirectResponse(
            url="/animals/",
            status_code=303,
        )

    animal = models.Animal(
        owner_id=user.id,
        tag_number=tag,
        name=clean_str(name, 50),
        breed=breed_name,
        sex=_parse_sex(sex),
        birth_date=birth,
        acquisition_date=acquired,
        source=clean_str(source, 100),
        pen=clean_str(pen, 50),
        status=_parse_status(status),
    )
    db.add(animal)

    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        add_flash(request, "error", f"Tag {tag} is already in use.")
        return RedirectResponse(
            url="/animals/",
            status_code=303,
        )

    record_event(
        db,
        actor=user,
        action=AuditAction.ANIMAL_CREATED,
        owner_id=animal.owner_id,
        summary=f"Added animal {tag}",
        details=" · ".join(
            part
            for part in (
                animal.name,
                animal.breed,
                f"Pen {animal.pen}" if animal.pen else None,
            )
            if part
        ),
        entity_type="animal",
        entity_id=animal.id,
        request=request,
    )
    await db.commit()

    add_flash(request, "success", f"Animal '{name}' of tag: {tag} added to the herd.")

    return RedirectResponse(
        url="/animals/",
        status_code=303,
    )


@router.post("/{animal_id}/edit", response_class=RedirectResponse)
async def update_animal(
    animal_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
    tag_number: Annotated[str, Form()],
    breed: Annotated[str, Form()],
    sex: Annotated[str, Form()],
    status: Annotated[str, Form()],
    name: Annotated[str | None, Form()] = None,
    birth_date: Annotated[str | None, Form()] = None,
    acquisition_date: Annotated[str | None, Form()] = None,
    source: Annotated[str | None, Form()] = None,
    pen: Annotated[str | None, Form()] = None,
):
    """
    "/api/animals/{animal_id}/edit" endpoint. updates the animals data based
    on the animal_id inputted
    """
    errors: dict[str, str] = {}

    animal = await animal_service.get_animal(db, animal_id, data_owner_id(user))
    if animal is None:
        add_flash(request, "warning", "That animal was not found.")
        return RedirectResponse(
            url="/animals/",
            status_code=303,
        )

    tag = clean_str(tag_number, 50)
    if not tag:
        errors["tag_number"] = "Tag number is required"
    else:
        existing_tag = await db.execute(
            select(models.Animal.id).where(
                models.Animal.owner_id == animal.owner_id,
                models.Animal.tag_number == tag,
                models.Animal.id != animal_id,
            )
        )
        existing_tag = existing_tag.scalars().first()
        if existing_tag:
            errors["tag_number"] = f"Tag {tag} is already in use"

    breed_name = clean_str(breed, 50)
    if not breed_name:
        errors["breed"] = "Breed is required"

    birth = parse_optional_date(birth_date, "birth_date", errors)
    acquired = parse_optional_date(acquisition_date, "acquisition_date", errors)

    if birth and acquired and acquired < birth:
        errors["acquisition_date"] = "Acquisition date cannot precede the birth date"

    if errors:
        add_flash(
            request, "error", "Could not save the animal: " + "; ".join(errors.values())
        )
        return RedirectResponse(
            url=f"/animals/{animal_id}",
            status_code=303,
        )

    animal.tag_number = tag
    animal.name = clean_str(name, 50)
    animal.breed = breed_name
    animal.sex = _parse_sex(sex)
    animal.birth_date = birth
    animal.acquisition_date = acquired
    animal.source = clean_str(source, 100)
    animal.pen = clean_str(pen, 50)
    animal.status = _parse_status(status)

    record_event(
        db,
        actor=user,
        action=AuditAction.ANIMAL_UPDATED,
        owner_id=animal.owner_id,
        summary=f"Updated animal {tag}",
        details=" · ".join(
            part
            for part in (
                animal.breed,
                f"Status: {animal.status.value}",
                f"Pen {animal.pen}" if animal.pen else None,
            )
            if part
        ),
        entity_type="animal",
        entity_id=animal.id,
        request=request,
    )

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        add_flash(request, "error", f"Tag {tag} is already in use.")
        return RedirectResponse(
            url=f"/animals/{animal_id}",
            status_code=303,
        )

    add_flash(
        request,
        "success",
        f"Animal '{name}' of tag: {tag} data has been succesfully updated.",
    )

    return RedirectResponse(
        url=f"/animals/{animal_id}",
        status_code=303,
    )


@router.post("/{animal_id}/weights", response_class=RedirectResponse)
async def add_weight_log(
    animal_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
    weight_kg: Annotated[str, Form()],
    recorded_on: Annotated[str | None, Form()] = None,
    notes: Annotated[str | None, Form()] = None,
):
    """
    "/api/animals/{animals_id}/weights endpoint. log a weighing, then refresh
    the animal's denormalised current weight.
    """

    errors: dict[str, str] = {}

    animal = await animal_service.get_animal(db, animal_id, data_owner_id(user))
    if animal is None:
        add_flash(request, "warning", "That animal was not found.")
        return RedirectResponse(
            url="/animals/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    try:
        weight = float(str(weight_kg).strip())
        if weight <= 0:
            errors["weight_kg"] = "Weight must be greater than zero"
        elif weight > MAX_WEIGHT_KG:
            errors["weight_kg"] = f"Weight looks wrong (max {MAX_WEIGHT_KG:.0f} kg)"
    except (TypeError, ValueError):
        weight = 0.0
        errors["weight_kg"] = "Weight must be a number"

    logged_on = (
        parse_optional_date(recorded_on, "recorded_on", errors)
        if recorded_on and recorded_on.strip()
        else None
    )
    if errors:
        add_flash(
            request, "error", "Could not log the weight: " + "; ".join(errors.values())
        )
        return RedirectResponse(
            url=f"/animals/{animal_id}",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    log = models.WeightLog(
        animal_id=animal.id,
        recorded_on=logged_on,
        weight_kg=weight,
        notes=clean_str(notes, 500),
    )
    db.add(log)
    await db.flush()

    record_event(
        db,
        actor=user,
        action=AuditAction.WEIGHT_LOGGED,
        owner_id=animal.owner_id,
        summary=f"Logged {weight} kg for {_animal_label(animal)}",
        details=" · ".join(
            part
            for part in (
                f"Recorded {format_date(log.recorded_on)}" if log.recorded_on else None,
                log.notes,
            )
            if part
        ),
        entity_type="animal",
        entity_id=animal.id,
        request=request,
    )

    await animal_service.refresh_current_weight(db, animal)
    await db.commit()

    add_flash(request, "success", f"Weight logged: {weight} kg.")

    return RedirectResponse(
        url=f"/animals/{animal_id}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{animal_id}/weights/{log_id}/delete", response_class=RedirectResponse)
async def delete_weight_log(
    animal_id: int,
    log_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
):
    """
    "/api/animals/{animal_id}/weights/{log_id}/delete" endpoint. delete a
    weight entry log from the database.
    """
    animal = await animal_service.get_animal(db, animal_id, data_owner_id(user))
    if animal is None:
        add_flash(request, "warning", "That animal was not found.")
        return RedirectResponse(
            url="/animals/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    log = await db.get(models.WeightLog, log_id)
    if log is None or log.animal_id != animal.id:
        add_flash(request, "warning", "That weight entry had already been removed.")
    else:
        weight = log.weight_kg
        recorded_on = log.recorded_on

        await db.delete(log)
        await db.flush()
        await animal_service.refresh_current_weight(db, animal)

        record_event(
            db,
            actor=user,
            action=AuditAction.WEIGHT_DELETED,
            owner_id=animal.owner_id,
            summary=f"Deleted a {weight} kg weight entry for {_animal_label(animal)}",
            details=f"Recorded {format_date(recorded_on)}" if recorded_on else None,
            entity_type="animal",
            entity_id=animal.id,
            request=request,
        )
        await db.commit()
        add_flash(request, "success", "Weight entry deleted.")

    return RedirectResponse(
        url=f"/animals/{animal_id}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/delete/{animal_id}", response_class=RedirectResponse)
async def delete_animal(
    animal_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
):
    """
    "/api/animals/delete/{animal_id}". remove an animal.

    the weight logs cascade, but the animal_id on expenses and revenues is
    "SET NULL" - so deleting an animal erases the audit trail of money that was
    actually spent on or earned from it. we therefore refuse when financial
    records reference the animal, and suggest marking it sold or culled instead.
    """

    animal = await animal_service.get_animal(db, animal_id, data_owner_id(user))
    if animal is None:
        add_flash(request, "warning", "That animal had already been removed.")
        return RedirectResponse(
            url="/animals/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    linked_expenses = await db.execute(
        select(models.Expense.id).where(models.Expense.animal_id == animal.id).limit(1)
    )
    linked_expenses = linked_expenses.scalars().first()

    linked_revenues = await db.execute(
        select(models.Revenue.id).where(models.Revenue.animal_id == animal.id).limit(1)
    )
    linked_revenues = linked_revenues.scalars().first()

    if linked_expenses or linked_revenues:
        add_flash(
            request,
            "error",
            f"Cannot delete '{animal.name}' of tag: {animal.tag_number}: it has financial records attached. "
            "Mark it as sold or culled instead.",
        )
        return RedirectResponse(
            url=f"/animals/{animal_id}",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    # capture the details we still need once the row is gone; the animal's
    # gallery rows cascade, but their s3 objects have to be removed by hand.
    image_rows = await db.execute(
        select(models.AnimalImage.image_file).where(
            models.AnimalImage.animal_id == animal.id
        )
    )
    image_files = list(image_rows.scalars())
    animal_name = animal.name
    tag_number = animal.tag_number
    owner_id = animal.owner_id

    await db.delete(animal)

    record_event(
        db,
        actor=user,
        action=AuditAction.ANIMAL_DELETED,
        owner_id=owner_id,
        summary=f"Removed animal {tag_number}",
        details=animal_name,
        entity_type="animal",
        entity_id=animal_id,
        request=request,
    )
    await db.commit()

    for filename in image_files:
        await delete_image(filename)

    add_flash(
        request,
        "success",
        f"Animal '{animal_name}' of tag: {tag_number} has been removed",
    )

    return RedirectResponse(
        url="/animals/",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{animal_id}/images/upload", response_class=RedirectResponse)
async def upload_animal_image(
    animal_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
    file: UploadFile = File(...),
):
    """
    "/api/animals/{animal_id}/images/upload" endpoint.

    add an image to an animal's gallery. the upload is appended to the list of
    existing images and the most recent one becomes the picture shown on the
    animal's profile page.
    """

    animal = await animal_service.get_animal(db, animal_id, data_owner_id(user))
    if animal is None:
        add_flash(request, "warning", "That animal was not found.")
        return RedirectResponse(
            url="/animals/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if not file.filename:
        add_flash(request, "error", "No image selected.")
        return RedirectResponse(
            url=f"/animals/{animal_id}",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    try:
        content = await file.read()

        if not content:
            add_flash(request, "error", "No image selected.")
            return RedirectResponse(
                url=f"/animals/{animal_id}",
                status_code=status.HTTP_303_SEE_OTHER,
            )

        if len(content) > settings.max_upload_size_bytes:
            add_flash(
                request,
                "error",
                "Image too large. Maximum size is "
                f"{settings.max_upload_size_bytes // (1024 * 1024)}MB.",
            )
            return RedirectResponse(
                url=f"/animals/{animal_id}",
                status_code=status.HTTP_303_SEE_OTHER,
            )

        try:
            processed_bytes, filename = _process_image(content)
        except UnidentifiedImageError:
            add_flash(
                request,
                "error",
                "Invalid image file. Please upload a JPG, PNG or WEBP image.",
            )
            return RedirectResponse(
                url=f"/animals/{animal_id}",
                status_code=status.HTTP_303_SEE_OTHER,
            )

        try:
            await store_animal_image(processed_bytes, filename)
        except ClientError:
            add_flash(request, "error", "Failed to upload image.")
            return RedirectResponse(
                url=f"/animals/{animal_id}",
                status_code=status.HTTP_303_SEE_OTHER,
            )
    finally:
        await file.close()

    image = models.AnimalImage(animal_id=animal.id, image_file=filename)
    db.add(image)
    await db.flush()

    record_event(
        db,
        actor=user,
        action=AuditAction.ANIMAL_PHOTO_ADDED,
        owner_id=animal.owner_id,
        summary=f"Added a photo to {_animal_label(animal)}",
        entity_type="animal",
        entity_id=animal.id,
        request=request,
    )
    await db.commit()
    add_flash(request, "success", "Animal image uploaded.")

    return RedirectResponse(
        url=f"/animals/{animal_id}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{animal_id}/images/{image_id}/delete", response_class=RedirectResponse)
async def delete_animal_image(
    animal_id: int,
    image_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
):
    """
    "/api/animals/{animal_id}/images/{image_id}/delete" endpoint.

    delete an image that was related to an animal from the list
    """
    animal = await animal_service.get_animal(db, animal_id, data_owner_id(user))
    image = await db.get(models.AnimalImage, image_id)
    if animal is None or image is None or image.animal_id != animal.id:
        add_flash(request, "error", "Could not delete image.")
    else:
        filename = image.image_file
        await db.delete(image)

        record_event(
            db,
            actor=user,
            action=AuditAction.ANIMAL_PHOTO_REMOVED,
            owner_id=animal.owner_id,
            summary=f"Removed a photo from {_animal_label(animal)}",
            entity_type="animal",
            entity_id=animal.id,
            request=request,
        )
        await db.commit()
        await delete_image(filename)
        add_flash(request, "success", "Animal image deleted.")

    return RedirectResponse(
        url=f"/animals/{animal_id}",
        status_code=status.HTTP_303_SEE_OTHER,
    )
