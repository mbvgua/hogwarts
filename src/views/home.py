"""
the landing page: a farm-at-a-glance summary with the financial position front
and centre.

the earlier version of this controller imported Expense and Revenue, which did
not exist, and rendered only two of the four metrics it computed.
"""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from src.database.config import get_db
from src.database.models import User
from src.utils.auth import require_user
from src.schemas.animals import AnimalStatus
from src.services import animal_service
from src.services import finance_service as finance
from src.services.access import data_owner_id
from src.templating import templates

router = APIRouter(tags=["Home"])

DbSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(require_user)]


@router.get("/", response_class=HTMLResponse)
def homepage(request: Request):
    """
    "/" endpoint. renders the public homepage.
    """
    return templates.TemplateResponse(
        request,
        "index.html",
        {"title": "Homepage"},
    )


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard_page(request: Request, db: DbSession, user: CurrentUser):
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

    summary = finance.summarize(db, owner_id)
    year_summary = finance.summarize(
        db, owner_id, start=date(today.year, 1, 1), end=today
    )
    month_revenue, month_expenses, month_net = finance.monthly_totals(db, owner_id)

    monthly = finance.monthly_series(db, owner_id, months=12)
    status_counts = animal_service.count_by_status(db, owner_id)

    return templates.TemplateResponse(
        request,
        "dashboard.html",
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
            "expense_breakdown": finance.expenses_by_category(db, owner_id),
            "monthly": monthly,
            "monthly_peak": max(
                [float(p.revenue) for p in monthly]
                + [float(p.expenses) for p in monthly]
                + [1.0]
            ),
            "transactions": finance.recent_transactions(db, owner_id, limit=8),
            # --- herd ---
            "total_animals": animal_service.active_count(db, owner_id),
            "status_counts": status_counts,
            "average_weight": animal_service.average_current_weight(db, owner_id),
            "sold_count": status_counts.get(AnimalStatus.SOLD, 0),
            # --- misc ---
            "today": today,
            "month": month,
        },
    )
