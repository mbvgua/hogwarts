"""
schemas for the financial domain: expenses (money out) and revenue (money in).

the two category enums are the vocabularies the MVP calls for, and they double
as the allow-list the controllers validate submitted form values against.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.database.types import to_decimal


class ExpenseCategory(str, Enum):
    """the operational cost buckets listed in MVP section 2.C."""

    FEED = "feed"
    MEDICAL = "medical"
    LABOR = "labor"
    UTILITIES = "utilities"
    MAINTENANCE = "maintenance"
    OTHER = "other"

    @property
    def label(self) -> str:
        return {
            "feed": "Feed",
            "medical": "Veterinary / Medication",
            "labor": "Labor",
            "utilities": "Utilities",
            "maintenance": "Maintenance",
            "other": "Other",
        }[self.value]


class RevenueSource(str, Enum):
    """where money in came from: animal sales, breeding stock, farm outputs."""

    LIVE_ANIMAL = "live_animal"
    BREEDING_STOCK = "breeding_stock"
    CARCASS = "carcass"
    MANURE = "manure"
    OTHER = "other"

    @property
    def label(self) -> str:
        return {
            "live_animal": "Live Animal Sale",
            "breeding_stock": "Breeding Stock",
            "carcass": "Carcass / Meat",
            "manure": "Manure",
            "other": "Other",
        }[self.value]


class _PositiveAmountMixin(BaseModel):
    """
    rejects zero and negative money. a negative "expense" would silently behave
    like revenue and corrupt the profit figure, so it must never be stored.
    """

    # check_fields=False: "amount" is declared on the subclasses, not here, so
    # pydantic cannot see it while building this base class
    @field_validator("amount", mode="before", check_fields=False)
    @classmethod
    def _check_amount(cls, value: Decimal | float | str) -> Decimal:
        amount = to_decimal(value)
        if amount <= 0:
            raise ValueError("amount must be greater than zero")
        return amount


class ExpenseCreate(_PositiveAmountMixin):
    date: date
    category: ExpenseCategory
    amount: Decimal
    description: str | None = Field(default=None, max_length=500)
    animal_id: int | None = None


class RevenueCreate(_PositiveAmountMixin):
    date: date
    source: RevenueSource
    amount: Decimal
    buyer: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    animal_id: int | None = None


class ExpenseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    date: date
    category: ExpenseCategory
    amount: Decimal
    description: str | None
    animal_id: int | None
    created_at: datetime


class RevenueResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    date: date
    source: RevenueSource
    amount: Decimal
    buyer: str | None
    description: str | None
    animal_id: int | None
    created_at: datetime
