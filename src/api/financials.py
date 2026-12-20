"""
financial routes: recording money out (expenses) and money in (revenue), plus
the profitability dashboard page.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.config import get_db
from src.database.models import Animal, Expense, Revenue, User
from src.utils.forms import (
    clean_str,
    parse_money,
    parse_optional_int,
    parse_required_date,
)
from src.utils.auth import require_user
from src.utils.dates import format_date
from src.schemas.animals import AnimalStatus
from src.schemas.audit import AuditAction
from src.schemas.financials import ExpenseCategory, RevenueSource
from src.services import animal_service
from src.services.access import data_owner_id
from src.services.audit import record_event
from src.templating import add_flash

router = APIRouter(prefix="/api/financials", tags=["Financials"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(require_user)]


async def _resolve_animal(
    db: AsyncSession,
    raw: str | None,
    errors: dict[str, str],
    owner_id: UUID | None,
) -> Animal | None:
    """
    validate the optional animal link, dropping it if the row is gone.

    the lookup is scoped to what the caller can see, so one farmer cannot attach
    a ledger entry to another farmer's animal (or discover that it exists).
    """

    animal_id = parse_optional_int(raw, "animal_id", errors)
    if animal_id is None:
        return None

    animal = await animal_service.get_animal(db, animal_id, owner_id)
    if animal is None:
        errors["animal_id"] = (
            f"Oops! Looks like the animal({animal_id}) no longer exists"
        )

    return animal


def _linked_animal(animal: Animal | None) -> str | None:
    """the animal reference shown in a ledger entry's history details."""

    if animal is None:
        return None

    if animal.name:
        return f"Animal {animal.name} ({animal.tag_number})"

    return f"Animal {animal.tag_number}"


@router.post("/expense/add", response_class=RedirectResponse)
async def add_expense(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    date: Annotated[str, Form()],
    category: Annotated[str, Form()],
    amount: Annotated[str, Form()],
    description: Annotated[str | None, Form()] = None,
    animal_id: Annotated[str | None, Form()] = None,
):
    """
    "/api/financials/expense/add" endpoint. records an expense.

    every field is validated before touching the database; a bad value re-renders
    the page with an inline message instead of raising a 500.
    """

    errors: dict[str, str] = {}
    scope_id = data_owner_id(user)

    entry_date = parse_required_date(date, "date", errors)

    try:
        parsed_category = ExpenseCategory(category.strip().lower())
    except ValueError:
        parsed_category = None
        errors["category"] = "Choose a valid category"

    parsed_amount = parse_money(amount, errors)
    animal = await _resolve_animal(db, animal_id, errors, scope_id)

    if errors:
        add_flash(
            request,
            "error",
            "Could not save the expense: " + "; ".join(errors.values()),
        )
        return RedirectResponse(
            url="/financials/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    # a linked entry belongs to the animal's owner even when an admin records it,
    # so the farmer who owns the animal still sees the money on their page.
    expense = Expense(
        owner_id=animal.owner_id if animal else user.id,
        date=entry_date,
        category=parsed_category,
        amount=parsed_amount,
        description=clean_str(description, 500),
        animal_id=animal.id if animal else None,
    )
    db.add(expense)
    await db.flush()

    record_event(
        db,
        actor=user,
        action=AuditAction.EXPENSE_ADDED,
        owner_id=expense.owner_id,
        summary=f"Recorded expense of {parsed_amount}",
        details=" · ".join(
            part
            for part in (
                parsed_category.value.replace("_", " ").title(),
                format_date(entry_date),
                _linked_animal(animal),
            )
            if part
        ),
        entity_type="expense",
        entity_id=expense.id,
        request=request,
    )
    await db.commit()

    add_flash(request, "success", f"Expense of {parsed_amount} recorded.")

    return RedirectResponse(
        url="/financials/",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/revenue/add", response_class=RedirectResponse)
async def add_revenue(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    date: Annotated[str, Form()],
    source: Annotated[str, Form()],
    amount: Annotated[str, Form()],
    buyer: Annotated[str | None, Form()] = None,
    description: Annotated[str | None, Form()] = None,
    animal_id: Annotated[str | None, Form()] = None,
):
    """
    "/api/financials/revenue/add" endpoint.
    records money in: a live animal sale, breeding stock or other output.
    """

    errors: dict[str, str] = {}
    scope_id = data_owner_id(user)

    entry_date = parse_required_date(date, "date", errors)

    try:
        parsed_source = RevenueSource(source.strip().lower())
    except ValueError:
        parsed_source = None
        errors["source"] = "Choose a valid source"

    parsed_amount = parse_money(amount, errors)
    animal = await _resolve_animal(db, animal_id, errors, scope_id)

    if errors:
        add_flash(
            request,
            "error",
            "Could not save the revenue: " + "; ".join(errors.values()),
        )
        return RedirectResponse(
            url="/financials/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    revenue = Revenue(
        owner_id=animal.owner_id if animal else user.id,
        date=entry_date,
        source=parsed_source,
        amount=parsed_amount,
        buyer=clean_str(buyer, 100),
        description=clean_str(description, 500),
        animal_id=animal.id if animal else None,
    )

    # a sale of a specific animal flips that animal to "sold" so the herd count
    # and the ledger cannot disagree with each other
    if animal is not None and parsed_source in (
        RevenueSource.LIVE_ANIMAL,
        RevenueSource.BREEDING_STOCK,
    ):
        animal.status = AnimalStatus.SOLD

    db.add(revenue)
    await db.flush()

    record_event(
        db,
        actor=user,
        action=AuditAction.REVENUE_ADDED,
        owner_id=revenue.owner_id,
        summary=f"Recorded revenue of {parsed_amount}",
        details=" · ".join(
            part
            for part in (
                parsed_source.value.replace("_", " ").title(),
                format_date(entry_date),
                _linked_animal(animal),
                f"Buyer {revenue.buyer}" if revenue.buyer else None,
            )
            if part
        ),
        entity_type="revenue",
        entity_id=revenue.id,
        request=request,
    )
    await db.commit()

    add_flash(request, "success", f"Revenue of {parsed_amount} recorded.")

    return RedirectResponse(
        url="/financials/",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/expense/delete/{expense_id}", response_class=RedirectResponse)
async def delete_expense(
    expense_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
):
    """
    "/api/financials/expense/delete/{expense_id}" endpoint.
    delete an expense record.
    """
    scope_id = data_owner_id(user)
    expense = await db.get(Expense, expense_id)
    if expense is None or (scope_id is not None and expense.owner_id != scope_id):
        add_flash(request, "warning", "That expense had already been removed.")
    else:
        amount = expense.amount
        owner_id = expense.owner_id
        category = expense.category
        entry_date = expense.date

        await db.delete(expense)

        record_event(
            db,
            actor=user,
            action=AuditAction.EXPENSE_DELETED,
            owner_id=owner_id,
            summary=f"Deleted expense of {amount}",
            details=f"{category.value.replace('_', ' ').title()} · {format_date(entry_date)}",
            entity_type="expense",
            entity_id=expense_id,
            request=request,
        )
        await db.commit()
        add_flash(request, "success", f"Deleted expense of {amount}.")

    return RedirectResponse(
        url="/financials/",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/revenue/delete/{revenue_id}", response_class=RedirectResponse)
async def delete_revenue(
    revenue_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
):
    """
    "/api/financials/revenue/delete/{revenue_id}" endpoint.
    delete a revenue record.
    """
    scope_id = data_owner_id(user)
    revenue = await db.get(Revenue, revenue_id)
    if revenue is None or (scope_id is not None and revenue.owner_id != scope_id):
        add_flash(request, "warning", "That revenue entry had already been removed.")
    else:
        amount = revenue.amount
        owner_id = revenue.owner_id
        source = revenue.source
        entry_date = revenue.date

        await db.delete(revenue)

        record_event(
            db,
            actor=user,
            action=AuditAction.REVENUE_DELETED,
            owner_id=owner_id,
            summary=f"Deleted revenue of {amount}",
            details=f"{source.value.replace('_', ' ').title()} · {format_date(entry_date)}",
            entity_type="revenue",
            entity_id=revenue_id,
            request=request,
        )
        await db.commit()
        add_flash(request, "success", f"Deleted revenue of {amount}.")

    return RedirectResponse(
        url="/financials/",
        status_code=status.HTTP_303_SEE_OTHER,
    )
