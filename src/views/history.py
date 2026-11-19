"""
the in-app history page.

farmers see the entries for their own farm, including changes an admin made to
their records. admins see everything. the page is read-only; entries are written
by src/services/audit.py from the routes that perform the work.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.database.config import get_db
from src.database import models
from src.schemas.audit import CATEGORY_ICONS, CATEGORY_LABELS, AuditCategory
from src.services.access import data_owner_id
from src.utils.auth import require_user
from src.templating import templates

router = APIRouter(tags=["History"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[models.User, Depends(require_user)]

PAGE_SIZE = 20  #: entries shown per page of the feed


@router.get("/history", response_class=HTMLResponse)
async def history_page(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    category: Annotated[str | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
):
    """
    "/history" endpoint. renders the colour-coded activity feed.

    the category filter is kept in the query string so a filtered view can be
    refreshed or bookmarked, the same way the animal inventory works.
    """

    scope_id = data_owner_id(user)

    active_category = None
    if category and category != "all":
        try:
            active_category = AuditCategory(category.strip().lower())
        except ValueError:
            active_category = None  # unknown filter: fall back to everything

    scope_filters = []
    if scope_id is not None:
        scope_filters.append(models.AuditLog.owner_id == scope_id)

    # counts for the filter pills always describe the whole scope, not the
    # currently selected category, so the numbers do not change as you browse.
    count_rows = await db.execute(
        select(models.AuditLog.category, func.count(models.AuditLog.id))
        .where(*scope_filters)
        .group_by(models.AuditLog.category)
    )
    counts = {
        getattr(row_category, "value", row_category): count
        for row_category, count in count_rows.all()
    }
    all_count = sum(counts.values())

    filters = list(scope_filters)
    if active_category is not None:
        filters.append(models.AuditLog.category == active_category)

    total = (
        await db.scalar(select(func.count(models.AuditLog.id)).where(*filters))
    ) or 0

    logs = (
        (
            await db.execute(
                select(models.AuditLog)
                .where(*filters)
                .options(selectinload(models.AuditLog.actor))
                .order_by(models.AuditLog.created_at.desc(), models.AuditLog.id.desc())
                .offset((page - 1) * PAGE_SIZE)
                .limit(PAGE_SIZE)
            )
        )
        .scalars()
        .all()
    )

    categories = [
        {
            "value": audit_category.value,
            "label": CATEGORY_LABELS[audit_category],
            "icon": CATEGORY_ICONS[audit_category],
            "count": counts.get(audit_category.value, 0),
        }
        for audit_category in AuditCategory
    ]

    return templates.TemplateResponse(
        request,
        "history.html",
        {
            "title": "History",
            "current_user": user,
            "logs": list(logs),
            "categories": categories,
            "all_count": all_count,
            "category_filter": (
                active_category.value if active_category is not None else "all"
            ),
            "page": page,
            "pages": max(1, -(-total // PAGE_SIZE)),
            "total": total,
        },
    )
