"""
animal and herd routes: the inventory list, individual profiles and weight
logging.

NOTE: the previous version imported from a non-existent "app" package, stored
birth dates as datetime.date into a DateTime column, and crashed with a 500 on
a duplicate tag number because the unique constraint was never handled.
"""

from typing import Annotated

from decimal import Decimal

from fastapi import APIRouter, Depends, Form, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.database.config import get_db
from src.database import models
from src.utils.forms import clean_str, parse_optional_date
from src.utils.auth import require_user
from src.schemas.animals import AnimalSex, AnimalStatus
from src.services import animal_service
from src.templating import add_flash, templates

router = APIRouter(prefix="/animals", tags=["Animals"])

DbSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[models.User, Depends(require_user)]

PAGE_SIZE = 25  #: how many animals one page of the inventory shows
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


@router.get("/", response_class=HTMLResponse)
def list_animals(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    q: Annotated[str | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
    pen: Annotated[str | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
):
    """
    the herd inventory with search and filters.

    filters combine with AND, and the counts come from animal_service so the
    summary tiles agree with what the table is showing.
    """

    stmt = select(models.Animal)

    if q and q.strip():
        needle = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                models.Animal.tag_number.ilike(needle), models.Animal.name.ilike(needle)
            )
        )

    if status and status.strip() and status != "all":
        try:
            stmt = stmt.where(
                models.Animal.status == models.AnimalStatus(status.strip().lower())
            )
        except ValueError:
            pass  # unknown status in the query string: ignore the filter

    if pen and pen.strip():
        stmt = stmt.where(models.Animal.pen == pen.strip())

    total = len(list(db.execute(stmt).scalars()))

    stmt = (
        stmt.order_by(models.Animal.tag_number)
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
    )
    animals = list(db.execute(stmt).scalars())

    pens = [
        row
        for row in db.execute(
            select(models.Animal.pen)
            .where(models.Animal.pen.is_not(None))
            .distinct()
            .order_by(models.Animal.pen)
        ).scalars()
    ]

    counts = animal_service.count_by_status(db)

    return templates.TemplateResponse(
        request,
        "animals.html",
        {
            "current_user": user,
            "animals": animals,
            "total": total,
            "page": page,
            "pages": max(1, -(-total // PAGE_SIZE)),
            "q": q or "",
            "status_filter": status or "all",
            "pen_filter": pen or "",
            "pens": pens,
            "statuses": list(AnimalStatus),
            "sexes": list(AnimalSex),
            "status_counts": counts,
            "active_count": counts[AnimalStatus.ACTIVE],
        },
    )


@router.get("/{animal_id}", response_class=HTMLResponse)
def animal_detail(
    animal_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
):
    """one animal's profile: weights, growth and the money linked to it."""

    animal = db.get(models.Animal, animal_id)
    if animal is None:
        add_flash(request, "warning", "That animal was not found.")
        return RedirectResponse(
            url="/animals/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    history = animal_service.weight_history(db, animal.id)
    # the most recent gain, which is the number that tells you how it is doing
    latest_adg = next((e.adg for e in reversed(history) if e.adg is not None), None)

    expenses = list(
        db.execute(
            select(models.Expense)
            .where(models.Expense.animal_id == animal.id)
            .order_by(models.Expense.date.desc(), models.Expense.id.desc())
        ).scalars()
    )
    revenues = list(
        db.execute(
            select(models.Revenue)
            .where(models.Revenue.animal_id == animal.id)
            .order_by(models.Revenue.date.desc(), models.Revenue.id.desc())
        ).scalars()
    )

    total_spent = sum((e.amount for e in expenses), Decimal("0.00"))
    total_earned = sum((r.amount for r in revenues), Decimal("0.00"))

    return templates.TemplateResponse(
        request,
        "animal_detail.html",
        {
            "current_user": user,
            "animal": animal,
            "history": history,
            "latest_adg": latest_adg,
            "expenses": expenses,
            "revenues": revenues,
            "total_spent": total_spent,
            "total_earned": total_earned,
            "statuses": list(AnimalStatus),
            "sexes": list(AnimalSex),
        },
    )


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
            "Mark it sold or culled instead.",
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
