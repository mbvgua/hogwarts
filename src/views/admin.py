"""
admin-only user management

every route on this router is behind "require_admin", so a farmer hitting any of
them gets a 403 rather than access. the safeguards worth calling out:
    * an admin cannot deactivate or demote themselves, which is what stops the
      farm from locking every admin out of the system;
    * the last remaining admin cannot be touched;
    * users are deactivated rather than deleted, preserving their audit trail.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.config import get_db
from src.database import models  # more explicit e.g models.User
from src.utils.auth import require_admin
from src.schemas.users import UserRole
from src.templating import templates
from src.api.admin import _count_admins

router = APIRouter(prefix="/admin", tags=["Admin"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
CurrentAdmin = Annotated[models.User, Depends(require_admin)]


@router.get("/users", response_class=HTMLResponse)
async def users_page(request: Request, db: DbSession, admin: CurrentAdmin):
    """
    "/admin/users" endpoint.
    it returns  a list of the users within the application and renders the
    "users.html" template that allows for an admin user to perform various
    operations. This route can only be reached by admins
    """
    data = await db.execute(
        select(models.User).order_by(models.User.created_at, models.User.username)
    )
    users = list(data.scalars().all())

    return templates.TemplateResponse(
        request,
        "pages/users.html",
        {
            "title": "Users",
            "current_user": admin,
            "users": users,
            "roles": list(UserRole),
            "admin_count": await _count_admins(db),
            "total_count": len(users),
            "active_count": sum(1 for u in users if u.is_active),
            "errors": {},
            "show_modal": False,
            "username": "",
            "email": "",
        },
    )
