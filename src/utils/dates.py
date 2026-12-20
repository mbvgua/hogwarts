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
