"""
animal and herd api: the inventory list, individual profiles and weight
logging.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.database.config import get_db
from src.database import models
from src.utils.forms import clean_str, parse_optional_date
from src.utils.auth import require_user
from src.schemas.animals import AnimalSex, AnimalStatus
from src.services import animal_service
from src.utils.images import (
    add_image,
    delete_image,
)
from src.templating import add_flash

router = APIRouter(prefix="/api/animals", tags=["Animals"])

DbSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[models.User, Depends(require_user)]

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


@router.post("/add", response_class=RedirectResponse)
def add_animal(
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
    errors: dict[str, str] = {}

    tag = clean_str(tag_number, 50)
    if not tag:
        errors["tag_number"] = "Tag number is required"
    elif db.execute(
        select(models.Animal.id).where(models.Animal.tag_number == tag)
    ).first():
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
        db.commit()
    except IntegrityError:
        db.rollback()
        add_flash(request, "error", f"Tag {tag} is already in use.")
        return RedirectResponse(
            url="/animals/",
            status_code=303,
        )

    add_flash(request, "success", f"Animal {tag} added to the herd.")

    return RedirectResponse(
        url="/animals/",
        status_code=303,
    )


@router.post("/{animal_id}/edit", response_class=RedirectResponse)
def update_animal(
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
    errors: dict[str, str] = {}

    animal = db.get(models.Animal, animal_id)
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
        clash = db.execute(
            select(models.Animal.id).where(
                models.Animal.tag_number == tag, models.Animal.id != animal_id
            )
        ).first()
        if clash:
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

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        add_flash(request, "error", f"Tag {tag} is already in use.")
        return RedirectResponse(
            url=f"/animals/{animal_id}",
            status_code=303,
        )

    add_flash(request, "success", f"Animal {tag} updated.")

    return RedirectResponse(
        url=f"/animals/{animal_id}",
        status_code=303,
    )


@router.post("/{animal_id}/weights", response_class=RedirectResponse)
def add_weight_log(
    animal_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
    weight_kg: Annotated[str, Form()],
    recorded_on: Annotated[str | None, Form()] = None,
    notes: Annotated[str | None, Form()] = None,
):
    """log a weighing, then refresh the animal's denormalised current weight."""

    errors: dict[str, str] = {}

    animal = db.get(models.Animal, animal_id)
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

    db.add(
        models.WeightLog(
            animal_id=animal.id,
            recorded_on=logged_on,
            weight_kg=weight,
            notes=clean_str(notes, 500),
        )
    )
    db.flush()

    animal_service.refresh_current_weight(db, animal)
    db.commit()

    add_flash(request, "success", f"Weight logged: {weight} kg.")

    return RedirectResponse(
        url=f"/animals/{animal_id}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{animal_id}/weights/{log_id}/delete", response_class=RedirectResponse)
def delete_weight_log(
    animal_id: int,
    log_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
):
    animal = db.get(models.Animal, animal_id)
    if animal is None:
        add_flash(request, "warning", "That animal was not found.")
        return RedirectResponse(
            url="/animals/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    log = db.get(models.WeightLog, log_id)
    if log is None or log.animal_id != animal.id:
        add_flash(request, "warning", "That weight entry had already been removed.")
    else:
        db.delete(log)
        db.flush()
        animal_service.refresh_current_weight(db, animal)
        db.commit()
        add_flash(request, "success", "Weight entry deleted.")

    return RedirectResponse(
        url=f"/animals/{animal_id}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/delete/{animal_id}", response_class=RedirectResponse)
def delete_animal(
    animal_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
):
    """
    remove an animal.

    the weight logs cascade, but the animal_id on expenses and revenues is
    "SET NULL" - so deleting an animal erases the audit trail of money that was
    actually spent on or earned from it. we therefore refuse when financial
    records reference the animal, and suggest marking it sold or culled instead.
    """

    animal = db.get(models.Animal, animal_id)
    if animal is None:
        add_flash(request, "warning", "That animal had already been removed.")
        return RedirectResponse(
            url="/animals/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    linked_expenses = db.execute(
        select(models.Expense.id).where(models.Expense.animal_id == animal.id).limit(1)
    ).first()
    linked_revenues = db.execute(
        select(models.Revenue.id).where(models.Revenue.animal_id == animal.id).limit(1)
    ).first()

    if linked_expenses or linked_revenues:
        add_flash(
            request,
            "error",
            f"Cannot delete {animal.tag_number}: it has financial records attached. "
            "Mark it as sold or culled instead.",
        )
        return RedirectResponse(
            url=f"/animals/{animal_id}",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    db.delete(animal)
    db.commit()

    add_flash(request, "success", f"Animal {animal.tag_number} removed.")

    return RedirectResponse(
        url="/animals/",
        status_code=status.HTTP_303_SEE_OTHER,
    )


# TODO: work on image logic from here
@router.post("/{animal_id}/images/upload", response_class=RedirectResponse)
async def upload_animal_image(
    animal_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
    file: UploadFile = File(...),
):
    if not file.filename:
        add_flash(request, "error", "No image selected.")
        return RedirectResponse(
            url=f"/animals/{animal_id}",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    try:
        # add_animal_image(db, animal_id, file.file)
        add_flash(request, "success", "Animal image updated.")
    except Exception:
        add_flash(request, "error", "Failed to upload image.")
    finally:
        await file.close()

    return RedirectResponse(
        url=f"/animals/{animal_id}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{animal_id}/images/add", response_class=RedirectResponse)
async def add_animal_image(
    animal_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
    file: UploadFile = File(...),
):
    if not file.filename:
        add_flash(request, "error", "No image selected.")
        return RedirectResponse(
            url=f"/animals/{animal_id}",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    try:
        add_image(db, animal_id, file.file)
        add_flash(request, "success", "Animal image added to gallery.")
    except Exception:
        add_flash(request, "error", "Failed to upload image.")
    finally:
        await file.close()

    return RedirectResponse(
        url=f"/animals/{animal_id}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{animal_id}/images/{image_id}/delete", response_class=RedirectResponse)
def delete_animal_image(
    animal_id: int,
    image_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
):
    success = delete_image(db, animal_id, image_id)
    if success:
        add_flash(request, "success", "Animal image deleted.")
    else:
        add_flash(request, "error", "Could not delete image.")

    return RedirectResponse(
        url=f"/animals/{animal_id}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


# @router.post("/{animal_id}/images/{image_id}/primary", response_class=RedirectResponse)
# def set_animal_image_primary(
#     animal_id: int,
#     image_id: int,
#     request: Request,
#     db: DbSession,
#     user: CurrentUser,
# ):
#     success = set_primary_image(db, animal_id, image_id)
#     if success:
#         add_flash(request, "success", "Primary image updated.")
#     else:
#         add_flash(request, "error", "Could not set primary image.")
#
#     return RedirectResponse(
#         url=f"/animals/{animal_id}",
#         status_code=status.HTTP_303_SEE_OTHER,
#     )
