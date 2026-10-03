"""
financial routes: recording money out (expenses) and money in (revenue), plus
the profitability dashboard page.

NOTE: this controller previously imported Expense and Revenue from the models,
but neither class existed in the database layer - the module raised ImportError
on import and the whole application refused to start. The classes now live in
src/database/models.py, and all of the arithmetic lives in
src/services/finance_service.py.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.database.config import get_db
from src.database.models import Animal, Expense, Revenue, User
from src.utils.forms import (
    clean_str,
    parse_money,
    parse_optional_int,
    parse_required_date,
)
from src.utils.auth import require_user
from src.schemas.animals import AnimalStatus
from src.schemas.financials import ExpenseCategory, RevenueSource
from src.services import finance_service as finance
from src.templating import add_flash, templates

router = APIRouter(prefix="/financials", tags=["Financials"])

DbSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(require_user)]


def _active_animals(db: Session) -> list[Animal]:
    """options for the optional "related animal" select on both entry forms."""

    return list(
        db.execute(
            select(Animal)
            .where(Animal.status == AnimalStatus.ACTIVE)
            .order_by(Animal.tag_number)
        ).scalars()
    )


def _resolve_animal(
    db: Session, raw: str | None, errors: dict[str, str]
) -> Animal | None:
    """validate the optional animal link, dropping it if the row is gone."""

    animal_id = parse_optional_int(raw, "animal_id", errors)
    if animal_id is None:
        return None

    animal = db.get(Animal, animal_id)
    if animal is None:
        errors["animal_id"] = "That animal no longer exists"

    return animal


@router.get("/", response_class=HTMLResponse)
def view_financials(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    start: Annotated[str | None, Query()] = None,
    end: Annotated[str | None, Query()] = None,
):
    """
    the profitability page: headline P&L, spend and income breakdowns, the
    monthly chart and both ledgers.

    the date filter is read from the query string so it survives a refresh and
    can be bookmarked.
    """

    range_start, range_end, range_errors = finance.parse_date_range(start, end)

    summary = finance.summarize(db, start=range_start, end=range_end)
    expense_breakdown = finance.expenses_by_category(
        db, start=range_start, end=range_end
    )
    revenue_breakdown = finance.revenue_by_source(db, start=range_start, end=range_end)
    monthly = finance.monthly_series(db, months=12)

    # the ledgers are capped so a long history cannot make the page unusable
    expenses = finance.list_expenses(db, start=range_start, end=range_end, limit=200)
    revenues = finance.list_revenues(db, start=range_start, end=range_end, limit=200)

    return templates.TemplateResponse(
        request,
        "financials.html",
        {
            "current_user": user,
            "today": date.today(),
            "summary": summary,
            "total_expenses": summary.total_expenses,
            "total_revenues": summary.total_revenue,
            "net_profit": summary.net_profit,
            "expense_breakdown": expense_breakdown,
            "revenue_breakdown": revenue_breakdown,
            "monthly": monthly,
            "monthly_peak": max(
                [float(p.revenue) for p in monthly]
                + [float(p.expenses) for p in monthly]
                + [1.0]
            ),
            "expenses": expenses,
            "revenues": revenues,
            "expense_categories": list(ExpenseCategory),
            "revenue_sources": list(RevenueSource),
            "animals": _active_animals(db),
            "range_start": start or "",
            "range_end": end or "",
            "range_errors": range_errors,
            "is_filtered": range_start is not None or range_end is not None,
        },
    )


@router.post("/expense/add", response_class=RedirectResponse)
def add_expense(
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
    record an expense.

    every field is validated before touching the database; a bad value re-renders
    the page with an inline message instead of raising a 500.
    """

    errors: dict[str, str] = {}

    entry_date = parse_required_date(date, "date", errors)

    try:
        parsed_category = ExpenseCategory(category.strip().lower())
    except ValueError:
        parsed_category = None
        errors["category"] = "Choose a valid category"

    parsed_amount = parse_money(amount, errors)
    animal = _resolve_animal(db, animal_id, errors)

    if errors:
        add_flash(
            request,
            "error",
            "Could not save the expense: " + "; ".join(errors.values()),
        )
        return RedirectResponse(url="/financials/", status_code=303)

    expense = Expense(
        date=entry_date,
        category=parsed_category,
        amount=parsed_amount,
        description=clean_str(description, 500),
        animal_id=animal.id if animal else None,
    )
    db.add(expense)
    db.commit()

    add_flash(request, "success", f"Expense of {parsed_amount} recorded.")

    return RedirectResponse(url="/financials/", status_code=303)


@router.post("/revenue/add", response_class=RedirectResponse)
def add_revenue(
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
    """record money in: a live animal sale, breeding stock or other output."""

    errors: dict[str, str] = {}

    entry_date = parse_required_date(date, "date", errors)

    try:
        parsed_source = RevenueSource(source.strip().lower())
    except ValueError:
        parsed_source = None
        errors["source"] = "Choose a valid source"

    parsed_amount = parse_money(amount, errors)
    animal = _resolve_animal(db, animal_id, errors)

    if errors:
        add_flash(
            request,
            "error",
            "Could not save the revenue: " + "; ".join(errors.values()),
        )
        return RedirectResponse(url="/financials/", status_code=303)

    revenue = Revenue(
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
    db.commit()

    add_flash(request, "success", f"Revenue of {parsed_amount} recorded.")

    return RedirectResponse(url="/financials/", status_code=303)


@router.post("/expense/delete/{expense_id}", response_class=RedirectResponse)
def delete_expense(
    expense_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
):
    expense = db.get(Expense, expense_id)
    if expense is None:
        add_flash(request, "warning", "That expense had already been removed.")
    else:
        amount = expense.amount
        db.delete(expense)
        db.commit()
        add_flash(request, "success", f"Deleted expense of {amount}.")

    return RedirectResponse(url="/financials/", status_code=303)


@router.post("/revenue/delete/{revenue_id}", response_class=RedirectResponse)
def delete_revenue(
    revenue_id: int,
    request: Request,
    db: DbSession,
    user: CurrentUser,
):
    revenue = db.get(Revenue, revenue_id)
    if revenue is None:
        add_flash(request, "warning", "That revenue entry had already been removed.")
    else:
        amount = revenue.amount
        db.delete(revenue)
        db.commit()
        add_flash(request, "success", f"Deleted revenue of {amount}.")

    return RedirectResponse(url="/financials/", status_code=303)
