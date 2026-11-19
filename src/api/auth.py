"""
authentication api: login, logout and registration.

NOTE:
    - login and logout are standard, registration however is not. a user can
      only be registered by a logged in admin. That endpoint is in the
      "admin.py" file
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.config import get_db
from src.database import models
from src.schemas.audit import AuditAction
from src.services.audit import record_event
from src.views.auth import _render_login
from src.utils.auth import SESSION_USER_KEY, get_current_user
from src.utils.passwords import verify_password
from src.templating import add_flash

router = APIRouter(prefix="/api/auth", tags=["Auth"])

DbSession = Annotated[AsyncSession, Depends(get_db)]


@router.post("/login", response_class=HTMLResponse)
async def login(
    request: Request,
    username: Annotated[str, Form()],
    password: Annotated[str, Form()],
    db: DbSession,
):
    user = await db.execute(
        select(models.User).where(
            or_(
                func.lower(models.User.username) == username.strip().lower(),
                func.lower(models.User.email) == username.strip().lower(),
            )
        )
    )
    user = user.scalar_one_or_none()

    # NOTE: the same generic message is returned whether the username is unknown
    # or the password is wrong, so the form cannot be used to enumerate accounts.
    if user is None or not verify_password(password, user.hashed_password):
        record_event(
            db,
            actor=None,
            action=AuditAction.LOGIN_FAILED,
            owner_id=user.id if user is not None else None,
            summary=f"Failed sign-in for '{username.strip()}'",
            details="Invalid username or password.",
            request=request,
        )
        await db.commit()

        return _render_login(
            request,
            error="Oops! Looks like you entered and invalid username or password. Try again?",
            username=username,
        )

    if not user.is_active:
        record_event(
            db,
            actor=None,
            action=AuditAction.LOGIN_BLOCKED,
            owner_id=user.id,
            summary=f"Blocked sign-in for deactivated account '{user.username}'",
            request=request,
        )
        await db.commit()

        return _render_login(
            request,
            error="Oh no! Looks like this account has been deactivated. Contact an administrator.",
            username=username,
        )

    request.session[SESSION_USER_KEY] = str(user.id)
    record_event(
        db,
        actor=user,
        action=AuditAction.LOGIN,
        summary=f"Signed in as '{user.username}'",
        entity_type="user",
        entity_id=user.id,
        request=request,
    )
    await db.commit()

    add_flash(request, "success", f"Welcome back, {user.username}.")

    return RedirectResponse(
        url="/dashboard",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/logout", response_class=RedirectResponse)
async def logout(
    request: Request,
    db: DbSession,
    user: models.User | None = Depends(get_current_user),
):

    if user is not None:
        record_event(
            db,
            actor=user,
            action=AuditAction.LOGOUT,
            summary=f"Signed out as '{user.username}'",
            entity_type="user",
            entity_id=user.id,
            request=request,
        )
        await db.commit()

    # clear session data, logging out user
    request.session.clear()

    if user is not None:
        add_flash(request, "info", "Oops! Looks like you have been logged out.")

    return RedirectResponse(
        url="/auth/login",
        status_code=status.HTTP_303_SEE_OTHER,
    )
