"""
schemas for the user domain. "UserRole" is declared here (rather than on the
model) so that the role vocabulary has exactly one definition which both the
pydantic validation layer and the SQLAlchemy Enum column can share.
"""

import uuid
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _validate_email(value: str) -> str:
    """
    lax address check: the farm's seeded accounts use reserved domains
    (admin@hogwarts.local), which pydantic's EmailStr refuses, so validate the
    shape rather than deliverability - same rule as src/api/admin.py.
    """

    cleaned = value.strip()
    if not cleaned:
        raise ValueError("email cannot be blank")
    if "@" not in cleaned or "." not in cleaned.rsplit("@", 1)[-1]:
        raise ValueError("Enter a valid email address.")
    return cleaned


class UserRole(str, Enum):
    """
    roles defined by the MVP:
        * ADMIN  - full system configuration and user management
        * FARMER - day to day data entry (animals, expenses, sales)
    """

    ADMIN = "admin"
    FARMER = "farmer"


class UserBase(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    email: str
    role: UserRole = UserRole.FARMER

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return _validate_email(v)


class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=128)

    @field_validator("username")
    @classmethod
    def strip_username(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("username cannot be blank")
        return cleaned


class UserUpdate(BaseModel):
    """
    the fields a user may change about their own account.

    every field is optional so the endpoint only touches what was submitted.
    a password change is a separate concern (see "PasswordChange"), so it
    deliberately does not appear here.
    """

    username: str | None = Field(default=None, min_length=3, max_length=50)
    email: str | None = Field(default=None)

    @field_validator("username")
    @classmethod
    def strip_username(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("username cannot be blank")
        return cleaned

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_email(v)


class PasswordChange(BaseModel):
    """
    changing a password always requires the current one, so possession of the
    session cookie alone is not enough to lock the owner out.
    """

    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class UserResponse(UserBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    is_active: bool
    created_at: datetime
