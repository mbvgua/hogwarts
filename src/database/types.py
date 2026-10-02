"""
custom column types.

the important one here is "Money". currency is stored as a fixed precision
DECIMAL (never a float) so that repeated additions do not accumulate the kind
of error you get with binary floating point - e.g. 0.1 + 0.2 != 0.3.

sqlite has no native DECIMAL type, so on that backend we bind the value as a
zero padded string and convert it back to Decimal on the way out. MariaDB gets
a real DECIMAL(12, 2) column. Both round trip exactly.
"""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from sqlalchemy import Numeric, String
from sqlalchemy.types import TypeDecorator

#: all money in the app is quantised to this many decimal places
MONEY_PRECISION = Decimal("0.01")


def to_decimal(value: Any) -> Decimal:
    """
    coerce user input or database output into a 2dp Decimal.

    floats are routed through str() on purpose: Decimal(0.1) exposes the binary
    representation error, while Decimal(str(0.1)) gives the number the user
    actually typed.
    """

    if isinstance(value, Decimal):
        return value.quantize(MONEY_PRECISION, rounding=ROUND_HALF_UP)

    if isinstance(value, float):
        value = repr(value)

    try:
        return Decimal(str(value)).quantize(MONEY_PRECISION, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{value!r} is not a valid monetary amount") from exc


def money_str(value: Any) -> str:
    """format a monetary amount for display, e.g. 1234.5 -> '1,234.50'."""

    return f"{to_decimal(value):,.2f}"


class Money(TypeDecorator):
    """
    a fixed precision currency column.

    python side it always deals in Decimal, which is what the finance service
    layer relies on for exact profit/loss arithmetic.
    """

    impl = Numeric(12, 2)
    cache_ok = True

    def load_dialect_impl(self, dialect):  # noqa: ANN001, ANN201
        if dialect.name == "sqlite":
            return dialect.type_descriptor(String(24))
        return dialect.type_descriptor(Numeric(12, 2))

    def process_bind_param(self, value: Any, dialect) -> Any:  # noqa: ANN001, ANN201
        if value is None:
            return None

        dec = to_decimal(value)
        # sqlite columns are TEXT here, so bind the string form
        return format(dec, "f") if dialect.name == "sqlite" else dec

    def process_result_value(self, value: Any, dialect) -> Decimal | None:  # noqa: ANN001, ANN201
        if value is None:
            return None

        if isinstance(value, Decimal):
            return to_decimal(value)

        return to_decimal(str(value))
