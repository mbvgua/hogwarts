"""
financial routes: recording money out (expenses) and money in (revenue), plus
the profitability dashboard page.
"""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.config import get_db
from src.database.models import Animal, User
from src.utils.auth import require_user
from src.schemas.animals import AnimalStatus
from src.schemas.financials import ExpenseCategory, RevenueSource
from src.services import finance_service
from src.services.access import data_owner_id
from src.templating import templates

router = APIRouter(prefix="/financials", tags=["Financials"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
current_user = Annotated[User, Depends(require_user)]


async def _active_animals(db: AsyncSession, owner_id: UUID | None) -> list[Animal]:
    """options for the optional "related animal" select on both entry forms."""

    query = select(Animal).where(Animal.status == AnimalStatus.ACTIVE)
    if owner_id is not None:
        query = query.where(Animal.owner_id == owner_id)

    data = await db.execute(query.order_by(Animal.tag_number))

    return list(data.scalars())


@router.get("/", response_class=HTMLResponse)
async def financials_page(
    request: Request,
    db: DbSession,
    user: current_user,
    start: Annotated[str | None, Query()] = None,
    end: Annotated[str | None, Query()] = None,
):
    """
    "/financials" endpoint.
    the profitability page: headline P&L, spend and income breakdowns, the
    monthly chart and both ledgers.

    the date filter is read from the query string so it survives a refresh and
    can be bookmarked.
    """

    range_start, range_end, range_errors = finance_service.parse_date_range(start, end)
    owner_id = data_owner_id(user)

    summary = await finance_service.summarize(
        db, owner_id, start=range_start, end=range_end
    )
    expense_breakdown = await finance_service.expenses_by_category(
        db, owner_id, start=range_start, end=range_end
    )
    revenue_breakdown = await finance_service.revenue_by_source(
        db, owner_id, start=range_start, end=range_end
    )
    monthly = await finance_service.monthly_series(db, owner_id, months=12)

    # the ledgers are capped so a long history cannot make the page unusable
    expenses = await finance_service.list_expenses(
        db, owner_id, start=range_start, end=range_end, limit=200
    )
    revenues = await finance_service.list_revenues(
        db, owner_id, start=range_start, end=range_end, limit=200
    )

    animals = await _active_animals(db, owner_id)

    return templates.TemplateResponse(
        request,
        "pages/financials.html",
        {
            "title": "Financials",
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
            "animals": animals,
            "range_start": start or "",
            "range_end": end or "",
            "range_errors": range_errors,
            "is_filtered": range_start is not None or range_end is not None,
        },
    )
