"""
the landing page: a farm-at-a-glance summary with the financial position front
and centre.

the earlier version of this controller imported Expense and Revenue, which did
not exist, and rendered only two of the four metrics it computed.
"""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import BASE_DIR
from src.database import models
from src.database.config import get_db
from src.database.models import User
from src.utils.auth import get_current_user, require_user
from src.schemas.animals import AnimalStatus
from src.services import animal_service
from src.services import finance_service as finance
from src.services.access import data_owner_id
from src.templating import templates
from src.utils.render_markdown import render_markdown_to_html

router = APIRouter(tags=["Home"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(require_user)]


@router.get("/", response_class=HTMLResponse)
async def homepage(
    request: Request,
    user: models.User | None = Depends(get_current_user),
):
    """
    "/" endpoint. renders the public homepage.
    """

    # already signed in? no reason to go to the homepage, go to dashboard
    if user is not None:
        return RedirectResponse(
            url="/dashboard",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    return templates.TemplateResponse(
        request,
        "pages/homepage.html",
        {"title": "Homepage"},
    )


@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard_page(request: Request, db: DbSession, user: CurrentUser):
    """
    "/dashboard" endpoint. headline numbers for the venture.

    three time horizons are shown side by side because they answer different
    questions:
        * all time   - has the venture made money overall?
        * this year  - is the current season profitable?
        * this month - where do i stand right now?
    """

    today = date.today()
    month = datetime.now().strftime("%B")
    owner_id = data_owner_id(user)

    summary = await finance.summarize(db, owner_id)
    year_summary = await finance.summarize(
        db, owner_id, start=date(today.year, 1, 1), end=today
    )
    month_revenue, month_expenses, month_net = await finance.monthly_totals(
        db, owner_id
    )

    monthly = await finance.monthly_series(db, owner_id, months=12)
    status_counts = await animal_service.count_by_status(db, owner_id)

    expense_breakdown = await finance.expenses_by_category(db, owner_id)
    transactions = await finance.recent_transactions(db, owner_id, limit=8)
    total_animals = await animal_service.active_count(db, owner_id)
    average_weight = await animal_service.average_current_weight(db, owner_id)

    return templates.TemplateResponse(
        request,
        "pages/dashboard.html",
        {
            "title": "Dashboard",
            "current_user": user,
            # --- money ---
            "summary": summary,
            "total_expenses": summary.total_expenses,
            "total_revenues": summary.total_revenue,
            "net_profit": summary.net_profit,
            "year_summary": year_summary,
            "month_revenue": month_revenue,
            "month_expenses": month_expenses,
            "month_net": month_net,
            "expense_breakdown": expense_breakdown,
            "monthly": monthly,
            "monthly_peak": max(
                [float(p.revenue) for p in monthly]
                + [float(p.expenses) for p in monthly]
                + [1.0]
            ),
            "transactions": transactions,
            # --- herd ---
            "total_animals": total_animals,
            "status_counts": status_counts,
            "average_weight": average_weight,
            "sold_count": status_counts.get(AnimalStatus.SOLD, 0),
            # --- misc ---
            "today": today,
            "month": month,
        },
    )


@router.get("/changelog", response_class=HTMLResponse)
def changelog(request: Request):
    """
    "/changelog" endpoint.

    renders the "CHANGELOG" file using proper html and css styling
    """
    changelog_file = BASE_DIR.parent / "CHANGELOG"

    if not changelog_file.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Changelog not found.",
        )

    content = render_markdown_to_html(changelog_file)

    return templates.TemplateResponse(
        request,
        "pages/changelog.html",
        {
            "content": content,
        },
    )


@router.get("/privacy-policy", response_class=HTMLResponse)
def privacy_policy(request: Request):
    """
    "/privacy-policy" endpoint.

    renders the privacy-policy page
    """
    privacy_policy_file = BASE_DIR.parent / "PRIVACY.md"

    if not privacy_policy_file.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Privacy policy not found.",
        )

    content = render_markdown_to_html(privacy_policy_file)

    return templates.TemplateResponse(
        request,
        "pages/privacy_policy.html",
        {
            "content": content,
        },
    )
