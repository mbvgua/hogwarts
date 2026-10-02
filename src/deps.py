"""
shared FastAPI dependencies: authentication, role based access control and the
reusable bits of validation/parsing that every controller needs.

RBAC map (MVP section 2.A):
    * ADMIN  - full access, including /users
    * FARMER - day to day data entry; blocked from admin-only routes
"""

import uuid
from collections.abc import Callable
from datetime import date
from decimal import Decimal, InvalidOperation

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.database.config import get_db, local_session
from src.database.models import User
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


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User | None:
    """
    resolve the logged in user from the signed session cookie, or None.

    NOTE: the cookie is signed with SECRET_KEY, so the id inside it cannot be
    tampered with by the client. we still re-read the row on every request so
    that deactivating a user takes effect immediately rather than at next login.
    """

    user_id = _user_id_from_session(request)
    if user_id is None:
        return None

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        return None

    return user


def resolve_session_user(request: Request) -> User | None:
    """
    the same lookup, but opening its own short-lived session.

    needed by the exception handlers in main.py: they run outside the normal
    dependency graph, yet the error pages still have to render the navigation
    bar correctly for a signed-in visitor.
    """

    user_id = _user_id_from_session(request)
    if user_id is None:
        return None

    with local_session() as db:
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            return None

        # detach from the session so the object survives it being closed
        db.expunge(user)
        return user


def require_user(user: User | None = Depends(get_current_user)) -> User:
    """gate for any page that needs a signed in user."""

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_303_SEE_OTHER,
            headers={"Location": "/login"},
            detail="Authentication required",
        )

    return user


def require_role(
    role: UserRole,
) -> Callable[[User], User]:
    """
    build a dependency that only lets a user holding the given role through.

    usage:
        @router.post("/users/delete/{user_id}")
        def delete_user(user: User = Depends(require_role(UserRole.ADMIN))):
            ...

    NOTE: an unauthenticated visitor is redirected to the login page, but an
    authenticated user without the role gets a 403 - quietly bouncing a farmer
    to the login screen would be confusing.
    """

    def _dependency(user: User = Depends(require_user)) -> User:
        if user.role != role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This action requires the {role.value} role",
            )

        return user

    return _dependency


require_admin = require_role(UserRole.ADMIN)


# --------------------------------------------------------------------------
# form parsing helpers
#
# the original controllers fed raw Form(...) strings straight into the models,
# so a malformed date or a negative amount raised inside SQLAlchemy and surfaced
# as a 500. these helpers turn that into a value the controller can report back
# to the user as a field error.
# --------------------------------------------------------------------------


def parse_optional_date(raw: str | None, field: str, errors: dict[str, str]) -> date | None:
    """parse an HTML <input type="date"> value, recording an error if invalid."""

    if raw is None or not raw.strip():
        return None

    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        errors[field] = f"{field.replace('_', ' ').capitalize()} is not a valid date"
        return None


def parse_required_date(raw: str | None, field: str, errors: dict[str, str]) -> date | None:
    parsed = parse_optional_date(raw, field, errors)
    if parsed is None and field not in errors:
        errors[field] = f"{field.replace('_', ' ').capitalize()} is required"

    return parsed


def parse_money(raw: str | None, errors: dict[str, str], allow_zero: bool = False) -> Decimal | None:
    """
    parse a currency field. rejects non-numeric input, negatives and (unless
    "allow_zero") zero.
    """

    if raw is None or not str(raw).strip():
        errors["amount"] = "Amount is required"
        return None

    try:
        amount = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        errors["amount"] = "Amount must be a number"
        return None

    if not amount.is_finite():
        errors["amount"] = "Amount must be a real number"
        return None

    if amount < 0 or (amount == 0 and not allow_zero):
        errors["amount"] = (
            "Amount must be greater than zero" if not allow_zero else "Amount cannot be negative"
        )
        return None

    return amount.quantize(Decimal("0.01"))


def parse_optional_int(raw: str | None, field: str, errors: dict[str, str]) -> int | None:
    """parse an optional id field such as the "related animal" dropdown."""

    if raw is None or not str(raw).strip():
        return None

    try:
        return int(str(raw).strip())
    except ValueError:
        errors[field] = "Please choose a valid option"
        return None


def clean_str(raw: str | None, max_length: int | None = None) -> str | None:
    """normalise an optional free text field: strip, and empty becomes None."""

    if raw is None:
        return None

    value = raw.strip()
    if not value:
        return None

    return value[:max_length] if max_length else value


def lookup_user_by_username(db: Session, username: str) -> User | None:
    return db.execute(
        select(User).where(User.username == username)
    ).scalar_one_or_none()
