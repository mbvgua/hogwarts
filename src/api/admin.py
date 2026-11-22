"""
admin-only user management.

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
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.config import get_db
from src.database import models  # more explicit e.g models.User
from src.utils.auth import require_admin
from src.schemas.audit import AuditAction
from src.schemas.users import UserRole
from src.services.audit import record_event
from src.templating import add_flash
from src.utils.passwords import hash_password

router = APIRouter(prefix="/api/admin/users", tags=["Admin"])

MIN_PASSWORD_LENGTH = 8
DbSession = Annotated[AsyncSession, Depends(get_db)]
CurrentAdmin = Annotated[models.User, Depends(require_admin)]


async def _count_admins(db: AsyncSession) -> int:
    """
    returns a count of the admins within the application
    """
    data = await db.execute(
        select(func.count(models.User.id)).where(
            models.User.role == UserRole.ADMIN, models.User.is_active.is_(True)
        )
    )

    return data.scalar_one()


@router.post("/register", response_class=RedirectResponse)
async def register(
    request: Request,
    username: Annotated[str, Form()],
    email: Annotated[str, Form()],
    password: Annotated[str, Form()],
    db: DbSession,
    admin: CurrentAdmin,
):
    """
    "/api/admin/users/register"
    Admin-only user creation endpoint.
    Adds a new farmer account from the /users modal and redirects back to /users.
    """

    errors: dict[str, str] = {}
    username = username.strip()
    email = email.strip()

    # Validation
    if len(username) < 3:
        errors["username"] = "Username must be at least 3 characters."
    if "@" not in email or "." not in email.split("@")[-1]:
        errors["email"] = "Enter a valid email address."
    if len(password) < MIN_PASSWORD_LENGTH:
        errors["password"] = (
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
        )

    existing_user = await db.execute(
        select(models.User).where(
            or_(
                func.lower(models.User.username) == username.lower(),
                func.lower(models.User.email) == email.lower(),
            )
        )
    )
    existing_user = existing_user.scalar_one_or_none()

    if not errors and existing_user is not None:
        errors["username"] = (
            f"User '{existing_user.username}' already exists. "
            "Choose a different username or email."
        )

    # Flash every validation error and send the admin back to the users list
    if errors:
        add_flash(
            request,
            "error",
            "Could not add the user: " + "; ".join(errors.values()),
        )
        return RedirectResponse(
            url="/admin/users",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    new_user = models.User(
        username=username,
        email=email,
        hashed_password=hash_password(password),
        role=UserRole.FARMER,
    )
    db.add(new_user)

    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        add_flash(
            request,
            "warning",
            f"User was not added. An error occurred: {e}. Try again?",
        )
        return RedirectResponse(
            url="/admin/users",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    await db.refresh(new_user)

    record_event(
        db,
        actor=admin,
        action=AuditAction.USER_CREATED,
        owner_id=new_user.id,
        summary=f"Created user '{new_user.username}'",
        details=f"{new_user.role.value.upper()} · {new_user.email}",
        entity_type="user",
        entity_id=new_user.id,
        request=request,
    )
    await db.commit()

    # Flash success toast and redirect back to the users management page
    add_flash(request, "success", f"User '{new_user.username}' created successfully.")
    return RedirectResponse(
        url="/admin/users",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{user_id}/role", response_class=RedirectResponse)
async def change_role(
    user_id: UUID,
    request: Request,
    db: DbSession,
    admin: CurrentAdmin,
    role: Annotated[str, Form()],
):
    """
    "/api/admin/users/{user_id}/role" endpoint. for changing a users role from either
    UserRole.FARMER to UserRole.ADMIN and vice versa
    """
    target = await db.get(models.User, user_id)
    if target is None:
        add_flash(request, "warning", "That user no longer exists.")
        return RedirectResponse(
            url="/admin/users",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    try:
        new_role = UserRole(role.strip().lower())
    except ValueError:
        add_flash(request, "error", "Unknown role.")
        return RedirectResponse(
            url="/admin/users",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if target.id == admin.id and new_role != UserRole.ADMIN:
        add_flash(request, "error", "You cannot remove your own admin role.")
        return RedirectResponse(
            url="/admin/users",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if (
        target.role == UserRole.ADMIN
        and new_role != UserRole.ADMIN
        and await _count_admins(db) <= 1
    ):
        add_flash(request, "error", "At least one active admin must remain.")
        return RedirectResponse(
            url="/admin/users",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    old_role = target.role
    target.role = new_role

    record_event(
        db,
        actor=admin,
        action=AuditAction.USER_ROLE_CHANGED,
        owner_id=target.id,
        summary=f"Changed role for '{target.username}'",
        details=f"{old_role.value.upper()} → {new_role.value.upper()}",
        entity_type="user",
        entity_id=target.id,
        request=request,
    )
    await db.commit()

    add_flash(
        request,
        "success",
        f"{target.username} now has a role of '{new_role.value.upper()}'.",
    )

    return RedirectResponse(
        url="/admin/users",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{user_id}/toggle", response_class=RedirectResponse)
async def toggle_active(
    user_id: UUID,
    request: Request,
    db: DbSession,
    admin: CurrentAdmin,
):
    """
    "/api/admin/users/{user_id}/toogle" endpoint. either activate or deactivate a Users
    account. Keeps logs intact
    """
    target = await db.get(models.User, user_id)
    if target is None:
        add_flash(request, "warning", "That user no longer exists.")
        return RedirectResponse(
            url="/admin/users",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if target.id == admin.id:
        add_flash(request, "error", "You cannot deactivate your own account.")
        return RedirectResponse(
            url="/admin/users",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if (
        target.is_active
        and target.role == UserRole.ADMIN
        and await _count_admins(db) <= 1
    ):
        add_flash(request, "error", "At least one active admin must remain.")
        return RedirectResponse(
            url="/admin/users",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    target.is_active = not target.is_active
    state = "reactivated" if target.is_active else "deactivated"

    record_event(
        db,
        actor=admin,
        action=(
            AuditAction.USER_ACTIVATED
            if target.is_active
            else AuditAction.USER_DEACTIVATED
        ),
        owner_id=target.id,
        summary=(
            f"Activated account '{target.username}'"
            if target.is_active
            else f"Deactivated account '{target.username}'"
        ),
        entity_type="user",
        entity_id=target.id,
        request=request,
    )
    await db.commit()

    add_flash(request, "success", f"{target.username} account is now {state}.")

    return RedirectResponse(
        url="/admin/users",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{user_id}/delete", response_class=RedirectResponse)
async def delete_user(
    user_id: UUID,
    request: Request,
    db: DbSession,
    admin: CurrentAdmin,
):
    """
    "/api/admin/users/{user_id}/delete" endpoint. remove an account outright.

    NOTE:
    - farm records carry the owner's id and cascade with the account, so deleting
      a user removes their animals, weight logs, images, expenses and revenues.
      deactivate the account instead when those records must be kept.
    """

    target = await db.get(models.User, user_id)
    if target is None:
        add_flash(request, "warning", "That user no longer exists.")
        return RedirectResponse(
            url="/admin/users",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if target.id == admin.id:
        add_flash(request, "error", "You cannot delete your own account.")
        return RedirectResponse(
            url="/admin/users",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    username = target.username
    target_id = target.id

    record_event(
        db,
        actor=admin,
        action=AuditAction.USER_DELETED,
        owner_id=target_id,
        summary=f"Deleted account '{username}'",
        entity_type="user",
        entity_id=target_id,
        request=request,
    )
    await db.commit()

    await db.delete(target)
    await db.commit()

    add_flash(
        request,
        "success",
        f"Account for '{username}' has been deleted.",
    )

    return RedirectResponse(
        url="/admin/users",
        status_code=status.HTTP_303_SEE_OTHER,
    )
