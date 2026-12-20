"""
shared jinja2 environment.

one Jinja2Templates instance is created here and imported by every controller,
which means the template directory is resolved from this module's location
rather than from the process working directory.

this module also registers the formatting filters and the flash message helper.
"""

from typing import Any
import random

from fastapi import Request
from fastapi.templating import Jinja2Templates

from src.config import get_settings
from src.database.types import money_str, to_decimal
from src.data import CONTACT, FLASH_STYLES, FARMING_TIPS
from src.utils.dates import format_age, format_date

settings = get_settings()
templates = Jinja2Templates(directory=str(settings.templates_dir))

# key under which queued flash messages are parked in the session cookie
FLASH_SESSION_KEY = "_flashes"


def add_flash(request: Request, category: str, message: str) -> None:
    """
    queue a one-shot message to show on the next rendered page.

    the message lives in the session (so it survives the redirect that usually
    follows a successful POST) and is popped off by the flash middleware in
    main.py before the response is rendered.
    """

    queue = request.session.get(FLASH_SESSION_KEY)
    if not isinstance(queue, list):
        queue = []
    queue.append({"category": category, "message": message})
    request.session[FLASH_SESSION_KEY] = queue


def flash_style(category: str) -> str:
    return FLASH_STYLES.get(category, "info")


def humanize(value: Any) -> str:
    """'live_animal' -> 'Live Animal'. used for enum-ish columns in the views."""

    if value is None:
        return ""
    return str(value).replace("_", " ").capitalize()


def percent(value: Any, places: int = 1) -> str:
    """format a ratio (0.1234) as a percentage string ('12.3%')."""

    if value is None:
        return "-"

    return f"{float(value) * 100:.{places}f}%"


def signed_money(value: Any) -> str:
    """
    format a profit/loss figure with an explicit + or - so the dashboard can
    distinguish a gain from a loss at a glance without relying on colour alone.
    """

    amount = to_decimal(value)
    formatted = money_str(abs(amount))
    return f"-{formatted}" if amount < 0 else f"+{formatted}"


def random_tip() -> str:
    """
    return a random farming tip on every render. Not bullet proof since it
    random, hence the tip might repeat itself severally
    """
    return random.choice(FARMING_TIPS)


# register custom filters
templates.env.filters["money"] = money_str
templates.env.filters["percent"] = percent
templates.env.filters["signed_money"] = signed_money
templates.env.filters["humanize"] = humanize
templates.env.filters["date"] = format_date
templates.env.filters["age"] = format_age

# register custom globals
templates.env.globals["flash_style"] = flash_style
templates.env.globals["random_tip"] = random_tip
templates.env.globals["active_statuses"] = ("active",)
templates.env.globals.update(
    site_name=settings.app_name,
    contact=CONTACT,
)
