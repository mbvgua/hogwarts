"""
schemas for the animal domain.
"""

from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AnimalSex(str, Enum):
    FEMALE = "female"
    MALE = "male"
    UNKNOWN = "unknown"


class AnimalStatus(str, Enum):
    """
    lifecycle states: "active, sold, culled, deceased".

    ACTIVE is the only state in which an animal still counts towards the herd
    headcount, which is what the dashboard reports.
    """

    ACTIVE = "active"
    SOLD = "sold"
    CULLED = "culled"
    DECEASED = "deceased"

    @property
    def label(self) -> str:
        return self.value.capitalize()


class AnimalBase(BaseModel):
    tag_number: str = Field(min_length=1, max_length=50)
    name: str | None = Field(default=None, max_length=50)
    breed: str = Field(min_length=1, max_length=50)
    sex: AnimalSex = AnimalSex.UNKNOWN
    birth_date: date | None = None
    acquisition_date: date | None = None
    source: str | None = Field(default=None, max_length=100)
    pen: str | None = Field(default=None, max_length=50)
    status: AnimalStatus = AnimalStatus.ACTIVE

    @field_validator("tag_number", "breed")
    @classmethod
    def strip_required(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("cannot be blank")
        return cleaned

    @field_validator("name", "source", "pen")
    @classmethod
    def blank_to_none(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class AnimalCreate(AnimalBase):
    pass


class AnimalUpdate(BaseModel):
    """
    schema for updating an animals data

    model config helps to prevent a user from sending in additional data
    alongside those required
    """

    model_config = ConfigDict(from_attributes=True)

    tag_number: str | None = Field(default=None, min_length=1, max_length=50)
    name: str | None = Field(default=None, max_length=50)
    breed: str | None = Field(default=None, min_length=1, max_length=50)
    sex: AnimalSex | None = None
    birth_date: date | None = None
    acquisition_date: date | None = None
    source: str | None = Field(default=None, max_length=100)
    pen: str | None = Field(default=None, max_length=50)
    status: AnimalStatus | None = None


class AnimalResponse(AnimalBase):
    """
    schema for response sent back to user

    model config helps to prevent a user from sending in additional data
    alongside those required
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    current_weight: float | None = None
