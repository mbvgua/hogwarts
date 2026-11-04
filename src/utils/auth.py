"""
shared FastAPI dependencies: authentication, role based access control and the
reusable bits of validation/parsing that every controller needs.

RBAC map:
    * ADMIN  - full access, including /users
    * FARMER - day to day data entry; blocked from admin-only routes
"""

import uuid
from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.config import get_db, AsyncSessionLocal
from src.database import models
from src.schemas.users import UserRole

# key under which the logged in user's id is stored in the session cookie
SESSION_USER_KEY = "user_id"


def _user_id_from_session(request: Request) -> uuid.UUID | None:
    """
    pull the user id out of the signed session cookie and coerce it back to a
    UUID.

    the cookie is JSON, so the id round-trips as a string while the primary key
    column is a UUID. an unparseable value is treated as "not signed in" rather
    than allowed to become a 500.
    """

    raw = request.session.get(SESSION_USER_KEY)
    if not raw:
        return None

    try:
        return uuid.UUID(str(raw))
    except (ValueError, AttributeError, TypeError):
        return None


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> models.User | None:
    """
    resolve the logged in user from the signed session cookie, or None.

    NOTE: the cookie is signed with SECRET_KEY, so the id inside it cannot be
    tampered with by the client. we still re-read the row on every request so
    that deactivating a user takes effect immediately rather than at next login.
    """

    user_id = _user_id_from_session(request)
    if user_id is None:
        return None

    user = await db.get(models.User, user_id)
    if user is None or not user.is_active:
        return None

    return user


async def resolve_session_user(request: Request) -> models.User | None:
    """
    the same lookup, but opening its own short-lived session.

    needed by the exception handlers in main.py: they run outside the normal
    dependency graph, yet the error pages still have to render the navigation
    bar correctly for a signed-in visitor.
    """

    user_id = _user_id_from_session(request)
    if user_id is None:
        return None

    async with AsyncSessionLocal() as db:
        user = await db.get(models.User, user_id)
        if user is None or not user.is_active:
            return None

        # detach from the session so the object survives it being closed
        # no await here!
        db.expunge(user)
        return user


async def require_user(
    user: models.User | None = Depends(get_current_user),
) -> models.User:
    """gate for any page that needs a signed in user."""

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_303_SEE_OTHER,
            headers={"Location": "/auth/login"},
            detail="Authentication required",
        )

    return user


def require_role(
    role: UserRole,
) -> Callable[[models.User], models.User]:
    """
    build a dependency that only lets a user holding the given role through.

    usage:
        @router.post("/users/delete/{user_id}")
        def delete_user(user: models.User = Depends(require_role(UserRole.ADMIN))):
            ...

    NOTE: an unauthenticated visitor is redirected to the login page, but an
    authenticated user without the role gets a 403 - quietly bouncing a farmer
    to the login screen would be confusing.
    """

    def _dependency(user: models.User = Depends(require_user)) -> models.User:
        if user.role != role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This action requires the {role.value} role",
            )

        return user

    return _dependency


require_admin = require_role(UserRole.ADMIN)


async def lookup_user_by_username(
    db: AsyncSession, username: str
) -> models.User | None:
    data = await db.execute(
        select(models.User).where(models.User.username == username),
    )

    return data.scalar_one_or_none()
