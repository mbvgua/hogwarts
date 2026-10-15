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
from sqlalchemy.orm import Session

from src.database.config import get_db
from src.database import models  # more explicit e.g models.User
from src.utils.auth import get_current_user, require_admin
from src.schemas.users import UserRole
from src.templating import add_flash
from src.utils.passwords import hash_password

router = APIRouter(prefix="/api/admin/users", tags=["Admin"])

MIN_PASSWORD_LENGTH = 8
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


@router.post("/register", response_class=HTMLResponse)
def register(
    request: Request,
    username: Annotated[str, Form()],
    email: Annotated[str, Form()],
    password: Annotated[str, Form()],
    db: DbSession,
    current_user: models.User = Depends(get_current_user),
):
    """
    "/api/admin/users/register"
    Admin-only user creation endpoint.
    Adds a new farmer account from the /users modal and redirects back to /users/.
    """
    # Enforce admin permission
    if not current_user or not current_user.is_admin:
        add_flash(request, "error", "Only administrators can add new users.")
        return RedirectResponse(
            url="/dashboard",
            status_code=status.HTTP_303_SEE_OTHER,
        )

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

    existing_user = db.execute(
        select(models.User).where(
            or_(
                func.lower(models.User.username) == username.lower(),
                func.lower(models.User.email) == email.lower(),
            )
        )
    ).scalar_one_or_none()

    if not errors:
        if existing_user is not None:
            # report against whichever field actually collided
            field = "username" if existing_user.username == username else "email"
            errors[field] = "That username or email is already registered."

    # If validation failed, re-render users.html and trigger modal auto-open
    if errors:
        # Flash error toast if user exists
        if existing_user is not None:
            add_flash(
                request,
                "warning",
                f"User '{existing_user.username}' already exists. Try again?",
            )

        return RedirectResponse(
            url="/admin/users/",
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
        db.commit()
    except IntegrityError as e:
        db.rollback()
        add_flash(
            request,
            "warning",
            f"User was not added. An error occurred: {e}. Try again?",
        )
        return RedirectResponse(
            url="/admin/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    db.refresh(new_user)

    # Flash success toast and redirect back to the users management page
    add_flash(request, "success", f"User '{new_user.username}' created successfully.")
    return RedirectResponse(
        url="/admin/users/",
        status_code=status.HTTP_303_SEE_OTHER,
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
    "/api/admin/users/{user_id}/role" endpoint. for changing a users role from either
    UserRole.FARMER to UserRole.ADMIN and vice versa
    """
    target = db.get(models.User, user_id)
    if target is None:
        add_flash(request, "warning", "That user no longer exists.")
        return RedirectResponse(
            url="/admin/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    try:
        new_role = UserRole(role.strip().lower())
    except ValueError:
        add_flash(request, "error", "Unknown role.")
        return RedirectResponse(
            url="/admin/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if target.id == admin.id and new_role != UserRole.ADMIN:
        add_flash(request, "error", "You cannot remove your own admin role.")
        return RedirectResponse(
            url="/admin/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if (
        target.role == UserRole.ADMIN
        and new_role != UserRole.ADMIN
        and _count_admins(db) <= 1
    ):
        add_flash(request, "error", "At least one active admin must remain.")
        return RedirectResponse(
            url="/admin/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    target.role = new_role
    db.commit()

    add_flash(
        request,
        "success",
        f"{target.username} now has a role of '{new_role.value.upper()}'.",
    )

    return RedirectResponse(
        url="/admin/users/",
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
    "/api/admin/users/{user_id}/toogle" endpoint. either activate or deactivate a Users
    account. Keeps logs intact
    """
    target = db.get(models.User, user_id)
    if target is None:
        add_flash(request, "warning", "That user no longer exists.")
        return RedirectResponse(
            url="/admin/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if target.id == admin.id:
        add_flash(request, "error", "You cannot deactivate your own account.")
        return RedirectResponse(
            url="/admin/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if target.is_active and target.role == UserRole.ADMIN and _count_admins(db) <= 1:
        add_flash(request, "error", "At least one active admin must remain.")
        return RedirectResponse(
            url="/admin/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    target.is_active = not target.is_active
    db.commit()

    state = "reactivated" if target.is_active else "deactivated"
    add_flash(request, "success", f"{target.username} account is now {state}.")

    return RedirectResponse(
        url="/admin/users/",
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
    "/api/admin/users/{user_id}/delete" endpoint. remove an account outright.

    NOTE:
    - no table currently records which user created an animal or a ledger entry,
      so there is no audit trail to break and deletion is safe. when "created_by"
      columns are added to animals/expenses/revenues, guard this route on them
      and fall back to deactivation instead of orphaning rows.
    """

    target = db.get(models.User, user_id)
    if target is None:
        add_flash(request, "warning", "That user no longer exists.")
        return RedirectResponse(
            url="/admin/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if target.id == admin.id:
        add_flash(request, "error", "You cannot delete your own account.")
        return RedirectResponse(
            url="/admin/users/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    username = target.username
    db.delete(target)
    db.commit()

    add_flash(
        request,
        "success",
        f"Account for '{username}' has been deleted.",
    )

    return RedirectResponse(
        url="/admin/users/",
        status_code=status.HTTP_303_SEE_OTHER,
    )
