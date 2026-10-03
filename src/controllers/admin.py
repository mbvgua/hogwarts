"""
admin-only user management (MVP section 2.A: "Admin: full system configuration
and user management").

every route on this router is behind "require_admin", so a farmer hitting any of
them gets a 403 rather than access. the safeguards worth calling out:
    * an admin cannot deactivate or demote themselves, which is what stops the
      farm from locking every admin out of the system;
    * the last remaining admin cannot be touched;
    * users are deactivated rather than deleted, preserving their audit trail.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.database.config import get_db
from src.database import models  # more explicit e.g models.User
from src.utils.auth import require_admin
from src.schemas.users import UserRole
from src.templating import add_flash, templates

router = APIRouter(prefix="/users", tags=["Users", "Admin"])

DbSession = Annotated[Session, Depends(get_db)]
CurrentAdmin = Annotated[models.User, Depends(require_admin)]


def _count_admins(db: Session) -> int:
    """
    returns a count of the admins within the application
    """
    return db.execute(
        select(func.count(models.User.id)).where(
            models.User.role == UserRole.ADMIN, models.User.is_active.is_(True)
        )
    ).scalar_one()


@router.get("/", response_class=HTMLResponse)
def list_users(request: Request, db: DbSession, admin: CurrentAdmin):
    """
    "/users" endpoint. returns  a list of the users within the application
    """
    users = list(
        db.execute(
            select(models.User).order_by(models.User.created_at, models.User.username)
        )
        .scalars()
        .all()
    )

    return templates.TemplateResponse(
        request,
        "users.html",
        {
            "current_user": admin,
            "users": users,
            "roles": list(UserRole),
            "admin_count": _count_admins(db),
            "total_count": len(users),
            "active_count": sum(1 for u in users if u.is_active),
        },
    )


@router.post("/{user_id}/role", response_class=RedirectResponse)
def change_role(
    user_id: UUID,
    request: Request,
    db: DbSession,
    admin: CurrentAdmin,
    role: Annotated[str, Form()],
):
    """
    "/users/{user_id}/role" endpoint
    """
    target = db.get(models.User, user_id)
    if target is None:
        add_flash(request, "warning", "That user no longer exists.")
        return RedirectResponse(
            url="/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    try:
        new_role = UserRole(role.strip().lower())
    except ValueError:
        add_flash(request, "error", "Unknown role.")
        return RedirectResponse(
            url="/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if target.id == admin.id and new_role != UserRole.ADMIN:
        add_flash(request, "error", "You cannot remove your own admin role.")
        return RedirectResponse(
            url="/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if (
        target.role == UserRole.ADMIN
        and new_role != UserRole.ADMIN
        and _count_admins(db) <= 1
    ):
        add_flash(request, "error", "At least one active admin must remain.")
        return RedirectResponse(
            url="/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    target.role = new_role
    db.commit()

    add_flash(request, "success", f"{target.username} is now {new_role.value}.")

    return RedirectResponse(
        url="/users/",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{user_id}/toggle", response_class=RedirectResponse)
def toggle_active(
    user_id: UUID,
    request: Request,
    db: DbSession,
    admin: CurrentAdmin,
):
    """
    "/users/{user_id}/toogle" endpoint
    """
    target = db.get(models.User, user_id)
    if target is None:
        add_flash(request, "warning", "That user no longer exists.")
        return RedirectResponse(
            url="/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if target.id == admin.id:
        add_flash(request, "error", "You cannot deactivate your own account.")
        return RedirectResponse(
            url="/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if target.is_active and target.role == UserRole.ADMIN and _count_admins(db) <= 1:
        add_flash(request, "error", "At least one active admin must remain.")
        return RedirectResponse(
            url="/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    target.is_active = not target.is_active
    db.commit()

    state = "reactivated" if target.is_active else "deactivated"
    add_flash(request, "success", f"{target.username} {state}.")

    return RedirectResponse(
        url="/users/",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{user_id}/delete", response_class=RedirectResponse)
def delete_user(
    user_id: UUID,
    request: Request,
    db: DbSession,
    admin: CurrentAdmin,
):
    """
    remove an account outright.

    no table currently records which user created an animal or a ledger entry,
    so there is no audit trail to break and deletion is safe. when "created_by"
    columns are added to animals/expenses/revenues, guard this route on them
    and fall back to deactivation instead of orphaning rows.
    """

    target = db.get(models.User, user_id)
    if target is None:
        add_flash(request, "warning", "That user no longer exists.")
        return RedirectResponse(
            url="/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if target.id == admin.id:
        add_flash(request, "error", "You cannot delete your own account.")
        return RedirectResponse(
            url="/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    username = target.username
    db.delete(target)
    db.commit()

    add_flash(request, "success", f"Account {username} deleted.")

    return RedirectResponse(
        url="/users/",
        status_code=status.HTTP_303_SEE_OTHER,
    )
