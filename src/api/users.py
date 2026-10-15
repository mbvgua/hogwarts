"""
handles basic user actions, namely:
    - updating username & email
    - adding profile image
    - changing password
    - deleting user account
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from PIL import UnidentifiedImageError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.schemas.users import UserResponse, UserUpdate
from src.utils.images import _save_image, delete_image
from src.config import get_settings
from src.database import models
from src.database.config import get_db
from src.utils.auth import require_user

router = APIRouter(prefix="/api/users", tags=["Api", "Users"])

DbSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[models.User, Depends(require_user)]
settings = get_settings()


@router.patch("/{user_id}/update", response_model=UserResponse)
async def update_user(
    user_id: int,
    updated_user: UserUpdate,
    user: CurrentUser,
    db: DbSession,
):
    """
    "/api/users/{user_id}/update"
    updates a users information, based on the "user_id" passed in as a parameter
    """
    if user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Oh no! Looks like you are not authorized to update this user.",
        )

    existing_user = (
        db.execute(select(models.User).where(models.User.id == user_id))
        .scalars()
        .first()
    )

    # if users does not exist, fail cleanly
    if not existing_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Oh no! User does not exist. Try again?",
        )

    # if user tried to update their email or username, ensure it does not exist
    # in the application to make it unique
    if (
        updated_user.username is not None
        and updated_user.username != existing_user.username
        and updated_user.email is not None
        and updated_user.email != existing_user.email
    ):
        # case-insensitive check to see if user already exists
        existing_username_or_email = (
            db.execute(
                select(models.User).where(
                    func.lower(models.User.username) == updated_user.username.lower()
                    or func.lower(models.User.email) == updated_user.email.lower()
                )
            )
            .scalars()
            .first()
        )

        if existing_username_or_email:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Email or Username is taken! Try again?",
            )

    # overwrites only the data fields passed in by the user, and not update all
    # of them, as those maybe become the default value('None')
    # .model_dump returns a dictionary
    updated_data = updated_user.model_dump(exclude_unset=True)

    for field, value in updated_data.items():
        setattr(existing_user, field, value)

    db.commit()
    db.refresh(existing_user)
    return existing_user


@router.post("/{user_id}/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_user_by_id(
    user_id: int,
    user: CurrentUser,
    db: DbSession,
):
    """
    "/api/users/{user_id}/delete"
    endpoint to delete user from the application using the "user_id" passed in.

    does not return any response data, but if successful, the response status code is
    204, which means action has successfully been performed, which in this case
    means user account has been deleted.
    """
    if user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Oh no! Looks like you are not authorized to delete this user.",
        )

    existing_user = (
        db.execute(select(models.User).where(models.User.id == user_id))
        .scalars()
        .first()
    )

    if not existing_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Oh no! Looks like the user does not exist. Try again?",
        )

    old_filename = existing_user.image_file

    db.delete(existing_user)
    db.commit()

    # delete profile pic only if everything is successful
    if old_filename:
        delete_image(old_filename)


@router.patch("{user_id}/picture", response_model=UserResponse)
def upload_profile_picture(
    user_id: int,
    file: UploadFile,
    user: CurrentUser,
    db: DbSession,
):
    """
    "/api/users/{user_id}/picture"
    endpoint to upload a user profile image based on the "user_id" passed in.
    """
    if user.id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Oops! You're not allowed to update this user's profile picture",
        )

    # NOTE: not using async, hence why using file.file
    content = file.file.read()

    # check if image size is greater than allowed quantitiy
    if len(content) > settings.max_upload_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File too large. Maximum size is {settings.max_upload_size_bytes // (1024*1024)}MB. Try again?",
        )

    try:
        new_filename = _save_image(content, settings.media_dir / "profiles")
    except UnidentifiedImageError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid image file. Please upload a valid image file(JPG, JPEG, WEBP, PNG)",
        ) from e

    old_filename = user.image_file
    user.image_file = new_filename

    # update and commit to database
    db.commit()
    db.refresh(user)

    # if commit is succesfule, delete old profile pic
    if old_filename:
        delete_image(old_filename)

    return user


@router.delete("{user_id}/picture", status_code=status.HTTP_204_NO_CONTENT)
def delete_profile_picture(
    user_id: int,
    user: CurrentUser,
    db: DbSession,
):
    """
    "/api/users/{user_id}/picture" endpoint to delete a user profile pic

    does not return any response data, but if successful, the response status code is
    204, which means action has successfully been performed, which in this case
    means user account has been deleted.
    """
    if user.id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Oops! You're not allowed to delete this user's profile picture",
        )

    old_filename = user.image_file

    if old_filename is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Oh no! There is no profile picture to delete.Try again?",
        )

    user.image_file = None

    db.commit()
    db.refresh(user)
    delete_image(old_filename)
