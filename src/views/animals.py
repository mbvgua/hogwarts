"""
animal and herd routes: the inventory list, individual profiles and weight
logging.
"""

from typing import Annotated

from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.config import get_db
from src.database import models
from src.utils.auth import require_user
from src.schemas.animals import AnimalSex, AnimalStatus
from src.services import animal_service
from src.services.access import data_owner_id
from src.utils.images import get_all_images
from src.templating import add_flash, templates

router = APIRouter(prefix="/animals", tags=["Animals"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[models.User, Depends(require_user)]

PAGE_SIZE = 10  #: how many animals one page of the inventory shows
MAX_WEIGHT_KG = 1000.0


@router.get("/", response_class=HTMLResponse)
async def animals_page(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    query: Annotated[str | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
    pen: Annotated[str | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
):
    """
    "/animals" enspoint. it render the "animals.html" template that displays
    the herd inventory with search and filters.

    filters combine with AND, and the counts come from animal_service so the
    summary tiles agree with what the table is showing.
    """

    owner_id = data_owner_id(user)
    sql_statement = select(models.Animal)
    if owner_id is not None:
        sql_statement = sql_statement.where(models.Animal.owner_id == owner_id)

    # if search query filter is set
    if query and query.strip():
        wildcard_query = f"%{query.strip()}%"
        sql_statement = sql_statement.where(
            or_(
                models.Animal.tag_number.ilike(wildcard_query),
                models.Animal.name.ilike(wildcard_query),
            )
        )

    # if status filter is set
    if status and status.strip() and status != "all":
        try:
            sql_statement = sql_statement.where(
                models.Animal.status == models.AnimalStatus(status.strip().lower())
            )
        except ValueError:
            pass  # unknown status in the query string: ignore the filter

    # if pen filter is set
    if pen and pen.strip() and pen != "all":
        try:
            sql_statement = sql_statement.where(models.Animal.pen == pen.strip())
        except ValueError:
            pass

    total = (await db.execute(sql_statement)).scalars()
    total = len(list(total))

    # pagination of repsonse
    data = (
        sql_statement.order_by(models.Animal.tag_number)
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
    )
    animals = (await db.execute(data)).scalars()
    animals = list(animals)

    pens_query = select(models.Animal.pen).where(models.Animal.pen.is_not(None))
    if owner_id is not None:
        pens_query = pens_query.where(models.Animal.owner_id == owner_id)

    pens = [
        row
        for row in (
            await db.execute(pens_query.distinct().order_by(models.Animal.pen))
        ).scalars()
    ]

    status_counts = await animal_service.count_by_status(db, owner_id)

    return templates.TemplateResponse(
        request,
        "pages/animals.html",
        {
            "title": "Animals",
            "current_user": user,
            "animals": animals,
            "total": total,
            "page": page,
            "pages": max(1, -(-total // PAGE_SIZE)),
            "query_filter": query or "",
            "status_filter": status or "all",
            "pen_filter": pen or "",
            "pens": pens,
            "statuses": list(AnimalStatus),
            "sexes": list(AnimalSex),
            "status_counts": status_counts,
            "active_count": status_counts[AnimalStatus.ACTIVE],
        },
    )


@router.get("/{animal_id}", response_class=HTMLResponse)
async def animal_detail_page(
    animal_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
):
    """
    "/animals/{animal_id}" endpoint.
    It renders the "animal_detail.html" page, with one animal's entire profile;
    weights, growth and the money linked to it.
    """

    owner_id = data_owner_id(user)
    animal = await animal_service.get_animal(db, animal_id, owner_id)
    if animal is None:
        add_flash(request, "warning", "That animal was not found.")
        return RedirectResponse(
            url="/animals/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    history = await animal_service.weight_history(db, animal.id)
    # the most recent gain, which is the number that tells you how it is doing
    latest_adg = next((e.adg for e in reversed(history) if e.adg is not None), None)

    expense_query = select(models.Expense).where(models.Expense.animal_id == animal.id)
    revenue_query = select(models.Revenue).where(models.Revenue.animal_id == animal.id)
    if owner_id is not None:
        expense_query = expense_query.where(models.Expense.owner_id == owner_id)
        revenue_query = revenue_query.where(models.Revenue.owner_id == owner_id)

    expenses = list(
        (
            await db.execute(
                expense_query.order_by(
                    models.Expense.date.desc(), models.Expense.id.desc()
                )
            )
        ).scalars()
    )
    revenues = list(
        (
            await db.execute(
                revenue_query.order_by(
                    models.Revenue.date.desc(), models.Revenue.id.desc()
                )
            )
        ).scalars()
    )

    total_spent = sum((e.amount for e in expenses), Decimal("0.00"))
    total_earned = sum((r.amount for r in revenues), Decimal("0.00"))

    # the gallery, oldest first; the latest entry is the one shown as the cover
    images = await get_all_images(db, animal.id)
    animal_image = images[-1] if images else None

    return templates.TemplateResponse(
        request,
        "pages/animal_detail.html",
        {
            "title": f"Animal Detail: {animal.id}",
            "current_user": user,
            "animal": animal,
            "animal_image": animal_image,
            "history": history,
            "latest_adg": latest_adg,
            "expenses": expenses,
            "revenues": revenues,
            "total_spent": total_spent,
            "total_earned": total_earned,
            "statuses": list(AnimalStatus),
            "sexes": list(AnimalSex),
            "images": images,
        },
    )
