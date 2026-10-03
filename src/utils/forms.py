"""
form parsing helpers

the original controllers fed raw Form(...) strings straight into the models,
so a malformed date or a negative amount raised inside SQLAlchemy and surfaced
as a 500. these helpers turn that into a value the controller can report back
to the user as a field error.
"""

from datetime import date
from decimal import Decimal, InvalidOperation


def parse_optional_date(
    raw: str | None,
    field: str,
    errors: dict[str, str],
) -> date | None:
    """parse an HTML <input type="date"> value, recording an error if invalid."""

    if raw is None or not raw.strip():
        return None

    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        errors[field] = f"{field.replace('_', ' ').capitalize()} is not a valid date"
        return None


def parse_required_date(
    raw: str | None, field: str, errors: dict[str, str]
) -> date | None:
    parsed = parse_optional_date(raw, field, errors)
    if parsed is None and field not in errors:
        errors[field] = f"{field.replace('_', ' ').capitalize()} is required"

    return parsed


def parse_money(
    raw: str | None, errors: dict[str, str], allow_zero: bool = False
) -> Decimal | None:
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
            "Amount must be greater than zero"
            if not allow_zero
            else "Amount cannot be negative"
        )
        return None

    return amount.quantize(Decimal("0.01"))


def parse_optional_int(
    raw: str | None, field: str, errors: dict[str, str]
) -> int | None:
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
