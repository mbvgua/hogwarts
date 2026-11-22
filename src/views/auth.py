"""
authentication routes: login and logout.

NOTE:
    - login and logout are standard, registration however is not. a user can
      only be registered by a logged in admin.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.config import get_db
from src.database import models
from src.utils.auth import get_current_user, require_user
from src.templating import templates

router = APIRouter(prefix="/auth", tags=["Auth"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[models.User, Depends(require_user)]
MIN_PASSWORD_LENGTH = 8


def _render_login(
    request: Request,
    *,
    error: str | None = None,
    username: str = "",
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "auth/login.html",
        {
            "title": "Login",
            "error": error,
            "username": username,
        },
    )


@router.get("/login", response_class=HTMLResponse)
async def login_page(
    request: Request,
    user: models.User | None = Depends(get_current_user),
):
    """
    "/auth/login" endpoint. renders the login page if the user is not logged in,
    else they'll be redirected to the homepage within app
    """
    # already signed in? no reason to show the form again
    if user is not None:
        return RedirectResponse(
            url="/dashboard",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    return _render_login(request)


@router.get("/account", response_class=HTMLResponse)
async def account_page(
    request: Request,
    user: CurrentUser,
):
    """
    "/auth/account" endpoint. renders the user profile & settings page
    """
    return templates.TemplateResponse(
        request,
        "pages/account.html",
        {
            "title": "Account",
            "current_user": user,
        },
    )
