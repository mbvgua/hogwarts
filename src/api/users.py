"""
handles the operations a signed-in user performs on their own account, namely:
    - updating their username & email
    - uploading / removing their profile picture
    - changing their password
    - deleting their own account

these are driven by the plain forms on the account page, so (like the animal
endpoints) they read form data, then redirect back with a flash message rather
than returning JSON. every route is scoped to the caller: the "{user_id}" in the
path has to match the signed-in user, which stops one account acting on another.
"""

from typing import Annotated
from uuid import UUID

from pydantic import ValidationError
from PIL import UnidentifiedImageError
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from botocore.exceptions import ClientError
from sqlalchemy.ext.asyncio import AsyncSession

from src.schemas.audit import AuditAction
from src.schemas.users import UserUpdate
from src.utils.images import _process_image, delete_image, upload_profile_image
from src.utils.passwords import hash_password, verify_password
from src.config import get_settings
from src.database import models
from src.database.config import get_db
from src.services.audit import record_event
from src.utils.auth import require_user
from src.templating import add_flash

router = APIRouter(prefix="/api/users", tags=["Users"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[models.User, Depends(require_user)]
settings = get_settings()

MIN_PASSWORD_LENGTH = 8
#: where every account action lands after it finishes
ACCOUNT_URL = "/auth/account"


def _back() -> RedirectResponse:
    """send the user back to the account page (POST/redirect/GET)."""

    return RedirectResponse(
        url=ACCOUNT_URL,
        status_code=status.HTTP_303_SEE_OTHER,
    )


def _validation_message(exc: ValidationError) -> str:
    """turn pydantic's errors into one readable flash sentence."""

    parts = []
    for error in exc.errors():
        field = str(error["loc"][-1]) if error["loc"] else "input"
        parts.append(f"{field.replace('_', ' ')}: {error['msg']}")
    return "; ".join(parts)


@router.post("/{user_id}/update", response_class=RedirectResponse)
async def update_account(
    user_id: UUID,
    request: Request,
    db: DbSession,
    user: CurrentUser,
    username: Annotated[str, Form()] = "",
    email: Annotated[str, Form()] = "",
):
    """
    "/api/users/{user_id}/update"
    update the caller's username and/or email from the account page.
    """

    if user.id != user_id:
        add_flash(request, "error", "You can only update your own account.")
        return _back()

    # lean on the schema for length / email-format validation
    try:
        payload = UserUpdate(username=username, email=email)
    except ValidationError as exc:
        add_flash(request, "error", f"Could not save: {_validation_message(exc)}.")
        return _back()

    errors: list[str] = []

    new_username = payload.username
    new_email = payload.email

    # uniqueness, checked per field and ignoring the caller's own row
    if new_username and new_username.lower() != user.username.lower():
        clash = await db.execute(
            select(models.User.id).where(
                func.lower(models.User.username) == new_username.lower(),
                models.User.id != user.id,
            )
        )
        clash = clash.first()
        if clash:
            errors.append(f"username '{new_username}' is already taken")

    if new_email and new_email.lower() != user.email.lower():
        clash = await db.execute(
            select(models.User.id).where(
                func.lower(models.User.email) == new_email.lower(),
                models.User.id != user.id,
            )
        )
        clash = clash.first()
        if clash:
            errors.append(f"email '{new_email}' is already registered")

    if errors:
        add_flash(request, "error", "Could not save: " + "; ".join(errors) + ".")
        return _back()

    changes: list[str] = []

    if new_username and new_username != user.username:
        user.username = new_username
        changes.append(f"Username → {new_username}")
    if new_email and new_email != user.email:
        user.email = new_email
        changes.append(f"Email → {new_email}")

    if changes:
        record_event(
            db,
            actor=user,
            action=AuditAction.PROFILE_UPDATED,
            owner_id=user.id,
            summary="Updated profile",
            details=" · ".join(changes),
            entity_type="user",
            entity_id=user.id,
            request=request,
        )

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        add_flash(request, "error", "That username or email is already in use.")
        return _back()

    add_flash(request, "success", "Your profile has been updated.")
    return _back()


@router.post("/{user_id}/password", response_class=RedirectResponse)
async def change_password(
    user_id: UUID,
    request: Request,
    db: DbSession,
    user: CurrentUser,
    current_password: Annotated[str, Form()],
    new_password: Annotated[str, Form()],
    confirm_new_password: Annotated[str, Form()],
):
    """
    "/api/users/{user_id}/password"
    change the caller's password after confirming the current one.
    """

    if user.id != user_id:
        add_flash(request, "error", "You can only change your own password.")
        return _back()

    if not verify_password(current_password, user.hashed_password):
        add_flash(request, "error", "Your current password is incorrect.")
        return _back()

    if len(new_password) < MIN_PASSWORD_LENGTH:
        add_flash(
            request,
            "error",
            f"New password must be at least {MIN_PASSWORD_LENGTH} characters.",
        )
        return _back()

    if new_password != confirm_new_password:
        add_flash(request, "error", "The new passwords do not match.")
        return _back()

    user.hashed_password = hash_password(new_password)

    record_event(
        db,
        actor=user,
        action=AuditAction.PASSWORD_CHANGED,
        owner_id=user.id,
        summary="Changed account password",
        entity_type="user",
        entity_id=user.id,
        request=request,
    )
    await db.commit()

    add_flash(request, "success", "Your password has been changed.")
    return _back()


@router.post("/{user_id}/picture", response_class=RedirectResponse)
async def upload_profile_picture(
    user_id: UUID,
    request: Request,
    db: DbSession,
    user: CurrentUser,
    file: UploadFile = File(...),
):
    """
    "/api/users/{user_id}/picture"
    store a new profile picture (resized/converted by the image utility) and
    drop the previous file once the new one is committed.
    """

    if user.id != user_id:
        add_flash(request, "error", "You can only update your own picture.")
        return _back()

    if not file.filename:
        add_flash(request, "error", "No image selected.")
        return _back()

    try:
        content = await file.read()

        if not content:
            add_flash(request, "error", "No image selected.")
            return _back()

        if len(content) > settings.max_upload_size_bytes:
            add_flash(
                request,
                "error",
                "Image too large. Maximum size is "
                f"{settings.max_upload_size_bytes // (1024 * 1024)}MB.",
            )
            return _back()

        try:
            processed_bytes, new_filename = _process_image(content)
        except UnidentifiedImageError:
            add_flash(
                request,
                "error",
                "Invalid image file. Please upload a valid image (JPG, PNG or WEBP).",
            )
            return _back()

        try:
            await upload_profile_image(processed_bytes, new_filename)
        except ClientError:
            add_flash(request, "error", "Failed to upload image. Please try again.")
            return _back()
    finally:
        await file.close()

    old_filename = user.image_file
    user.image_file = new_filename

    record_event(
        db,
        actor=user,
        action=AuditAction.PICTURE_UPDATED,
        owner_id=user.id,
        summary="Updated profile picture",
        entity_type="user",
        entity_id=user.id,
        request=request,
    )
    await db.commit()

    if old_filename:
        await delete_image(old_filename)

    add_flash(request, "success", "Your profile picture has been updated.")

    return _back()


@router.post("/{user_id}/picture/delete", response_class=RedirectResponse)
async def delete_profile_picture(
    user_id: UUID,
    request: Request,
    db: DbSession,
    user: CurrentUser,
):
    """
    "/api/users/{user_id}/picture/delete"
    remove the caller's profile picture, falling back to the default avatar.
    """

    if user.id != user_id:
        add_flash(request, "error", "You can only remove your own picture.")
        return _back()

    old_filename = user.image_file
    if old_filename is None:
        add_flash(request, "warning", "You do not have a profile picture to remove.")
        return _back()

    user.image_file = None

    record_event(
        db,
        actor=user,
        action=AuditAction.PICTURE_REMOVED,
        owner_id=user.id,
        summary="Removed profile picture",
        entity_type="user",
        entity_id=user.id,
        request=request,
    )
    await db.commit()
    await delete_image(old_filename)

    add_flash(request, "success", "Your profile picture has been removed.")
    return _back()


@router.post("/{user_id}/delete", response_class=RedirectResponse)
async def delete_account(
    user_id: UUID,
    request: Request,
    db: DbSession,
    user: CurrentUser,
):
    """
    "/api/users/{user_id}/delete"
    delete the caller's own account, sign them out and drop their picture.
    """

    if user.id != user_id:
        add_flash(request, "error", "You can only delete your own account.")
        return _back()

    old_filename = user.image_file
    username = user.username

    record_event(
        db,
        actor=user,
        action=AuditAction.ACCOUNT_DELETED,
        owner_id=user.id,
        summary=f"Deleted account '{username}'",
        entity_type="user",
        entity_id=user.id,
        request=request,
    )
    await db.commit()

    await db.delete(user)
    await db.commit()

    if old_filename:
        await delete_image(old_filename)

    # the account is gone, so drop the session and send them to the login page
    request.session.clear()
    add_flash(request, "success", f"Your account ({username}) has been deleted.")

    return RedirectResponse(url="/auth/login", status_code=status.HTTP_303_SEE_OTHER)
