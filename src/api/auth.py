"""
authentication api: login, logout and registration.

NOTE:
    - login and logout are standard, registration however is not. a user can
      only be registered by a logged in admin.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.database.config import get_db
from src.database import models
from src.views.auth import _render_login
from src.utils.auth import SESSION_USER_KEY, get_current_user
from src.schemas.users import UserRole
from src.utils.passwords import hash_password, verify_password
from src.templating import FLASH_STYLES, add_flash, templates

router = APIRouter(prefix="/api/auth", tags=["Users", "Auth"])

DbSession = Annotated[Session, Depends(get_db)]
MIN_PASSWORD_LENGTH = 8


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
    Admin-only user creation endpoint.
    Adds a new farmer account from the /users modal and redirects back to /users/.
    """
    # Enforce admin permission
    if not current_user or not current_user.is_admin:
        add_flash(request, "error", "Only administrators can add new users.")
        return RedirectResponse(
            url="/",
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
        users = (
            db.execute(select(models.User).order_by(models.User.username))
            .scalars()
            .all()
        )

        # Flash error toast if user exists
        if existing_user is not None:
            add_flash(
                request,
                "warning",
                f"User '{existing_user.username}' already exists. Try again?",
            )

        return RedirectResponse(
            url="/users/",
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
    except IntegrityError:
        db.rollback()
        users = (
            db.execute(select(models.User).order_by(models.User.username))
            .scalars()
            .all()
        )
        return templates.TemplateResponse(
            request,
            "users/index.html",
            {
                "errors": {"username": "That username or email is already taken."},
                "username": username,
                "email": email,
                "users": users,
                "show_modal": True,
            },
        )

    db.refresh(new_user)

    # Flash success toast and redirect back to the users management page
    add_flash(request, "success", f"User '{new_user.username}' created successfully.")
    return RedirectResponse(
        url="/users/",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/login", response_class=HTMLResponse)
def login(
    request: Request,
    username: Annotated[str, Form()],
    password: Annotated[str, Form()],
    db: DbSession,
):
    user = db.execute(
        select(models.User).where(
            or_(
                func.lower(models.User.username) == username.strip().lower(),
                func.lower(models.User.email) == username.strip().lower(),
            )
        )
    ).scalar_one_or_none()

    # NOTE: the same generic message is returned whether the username is unknown
    # or the password is wrong, so the form cannot be used to enumerate accounts.
    if user is None or not verify_password(password, user.hashed_password):
        return _render_login(
            request,
            error="Oops! Looks like you entered and invalid username or password. Try again?",
            username=username,
        )

    if not user.is_active:
        return _render_login(
            request,
            error="Oh no! Looks like this account has been deactivated. Contact an administrator.",
            username=username,
        )

    request.session[SESSION_USER_KEY] = str(user.id)
    add_flash(request, "success", f"Welcome back, {user.username}.")

    return RedirectResponse(
        url="/dashboard",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/logout", response_class=RedirectResponse)
def logout(request: Request, user: models.User | None = Depends(get_current_user)):

    # clear session data, logging out user
    request.session.clear()

    if user is not None:
        add_flash(request, "info", "Oops! Looks like you have been logged out.")

    return RedirectResponse(
        url="/auth/login",
        status_code=status.HTTP_303_SEE_OTHER,
    )
