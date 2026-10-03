"""
authentication routes: login, logout and registration.

the previous version of this controller was non-functional: it imported from a
package named "app" which does not exist, referenced a "verify_password"
function that was never written, called "get_password_hash" without importing
it, and posted to "/auth/login" while registering the route at "/login".
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.database.config import get_db
from src.database import models
from src.utils.auth import SESSION_USER_KEY, get_current_user
from src.schemas.users import UserRole
from src.utils.passwords import hash_password, verify_password
from src.templating import add_flash, templates

router = APIRouter(tags=["Users", "Auth"])

DbSession = Annotated[Session, Depends(get_db)]

MIN_PASSWORD_LENGTH = 8


def _render_login(
    request: Request,
    *,
    error: str | None = None,
    username: str = "",
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "login.html",
        {"error": error, "username": username},
    )


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, user: models.User | None = Depends(get_current_user)):
    # already signed in? no reason to show the form again
    if user is not None:
        return RedirectResponse(
            url="/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    return _render_login(request)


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
                models.User.username == username.strip(),
                models.User.email == username.strip(),
            )
        )
    ).scalar_one_or_none()

    # NOTE: the same generic message is returned whether the username is unknown
    # or the password is wrong, so the form cannot be used to enumerate accounts.
    if user is None or not verify_password(password, user.hashed_password):
        return _render_login(
            request,
            error="Invalid username or password.",
            username=username,
        )

    if not user.is_active:
        return _render_login(
            request,
            error="This account has been deactivated. Contact an administrator.",
            username=username,
        )

    request.session[SESSION_USER_KEY] = str(user.id)
    add_flash(request, "success", f"Welcome back, {user.username}.")

    return RedirectResponse(
        url="/",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/logout", response_class=RedirectResponse)
def logout(request: Request, user: models.User | None = Depends(get_current_user)):
    if user is not None:
        add_flash(request, "info", "You have been signed out.")

    request.session.clear()

    return RedirectResponse(
        url="/login",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/register", response_class=HTMLResponse)
def register_page(
    request: Request, user: models.User | None = Depends(get_current_user)
):
    if user is not None:
        return RedirectResponse(
            url="/",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    return templates.TemplateResponse(request, "register.html", {})


@router.post("/register", response_class=HTMLResponse)
def register(
    request: Request,
    username: Annotated[str, Form()],
    email: Annotated[str, Form()],
    password: Annotated[str, Form()],
    db: DbSession,
):
    """
    self-service registration.

    every account created here is a FARMER. promoting somebody to admin is an
    explicit action an admin takes from the /users page, which keeps the signup
    form from being a privilege escalation route.
    """

    errors: dict[str, str] = {}
    username = username.strip()
    email = email.strip()

    if len(username) < 3:
        errors["username"] = "Username must be at least 3 characters."
    if "@" not in email or "." not in email.split("@")[-1]:
        errors["email"] = "Enter a valid email address."
    if len(password) < MIN_PASSWORD_LENGTH:
        errors["password"] = (
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
        )

    if not errors:
        clash = db.execute(
            select(models.User).where(
                or_(models.User.username == username, models.User.email == email)
            )
        ).scalar_one_or_none()

        if clash is not None:
            # report against whichever field actually collided
            field = "username" if clash.username == username else "email"
            errors[field] = "That username or email is already registered."

    if errors:
        return templates.TemplateResponse(
            request,
            "register.html",
            {"errors": errors, "username": username, "email": email},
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
        # lost a race against a concurrent signup with the same username/email
        db.rollback()
        return templates.TemplateResponse(
            request,
            "register.html",
            {
                "errors": {"username": "That username is already taken."},
                "username": username,
                "email": email,
            },
        )

    db.refresh(new_user)
    request.session[SESSION_USER_KEY] = str(new_user.id)
    add_flash(request, "success", "Account created. Welcome to Hogwarts Farm.")

    return RedirectResponse(
        url="/",
        status_code=status.HTTP_303_SEE_OTHER,
    )
