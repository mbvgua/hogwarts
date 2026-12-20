"""date display helpers shared by templates and audit messages."""

from datetime import date, datetime
from typing import Any

DISPLAY_DATE_FORMAT = "%d-%m-%Y"


def format_date(value: Any) -> str:
    """format a date or datetime for display as dd-mm-yyyy."""

    if value is None:
        return "-"
    if isinstance(value, (date, datetime)):
        return value.strftime(DISPLAY_DATE_FORMAT)
    return str(value)


def format_age(days: int | None) -> str:
    """
    format an age in days using weeks, with no days shown.

    days are rounded to the nearest week first, then grouped into 4-week
    months so a young pig reads as "3 weeks" or "1 month 2 weeks" instead of
    rounding down to "0 months".
    """

    if days is None:
        return "-"

    total_weeks = max(0, round(days / 7))
    months, weeks = divmod(total_weeks, 4)

    parts = []
    if months:
        parts.append(f"{months} month{'s' if months != 1 else ''}")
    if weeks:
        parts.append(f"{weeks} week{'s' if weeks != 1 else ''}")

    return " ".join(parts) or "0 weeks"
