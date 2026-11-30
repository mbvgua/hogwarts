"""
public homepage endpoints.

the landing page is read-only except for the contact form. Visitors are
anonymous and nothing is persisted, so a submission is validated and emailed to
the address configured in the environment.
"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Form, Request, status
from fastapi.responses import RedirectResponse
from pydantic import ValidationError

from src.config import get_settings
from src.schemas.contact import ContactMessage, EmailError
from src.templating import add_flash
from src.utils.emails import send_contact_message

logger = logging.getLogger(__name__)
settings = get_settings()

router = APIRouter(prefix="/api", tags=["Home"])


def _back_to_contact() -> RedirectResponse:
    """return the visitor to the contact form, with the flash still visible."""

    return RedirectResponse(
        url="/#contact",
        status_code=status.HTTP_303_SEE_OTHER,
    )


async def _send_contact_message(contact: ContactMessage) -> None:
    """
    deliver the enquiry after the response has gone out.

    background tasks run outside the request, so a failure cannot change the
    flash message. Log it instead of letting the exception escape the task.
    """

    try:
        await send_contact_message(contact)
    except EmailError:
        logger.exception("contact email delivery failed")


@router.post("/contact", response_class=RedirectResponse)
async def contact_form(
    request: Request,
    background_tasks: BackgroundTasks,
    name: Annotated[str, Form()] = "",
    email: Annotated[str, Form()] = "",
    message: Annotated[str, Form()] = "",
):
    """
    accept a homepage enquiry, validate it, and email it to the site owner.

    every outcome redirects back to the form so a refresh cannot resend the
    message, and reports what happened through the flash stack.
    """

    # validate invalid data
    try:
        contact = ContactMessage(
            name=name.strip(),
            email=email.strip(),
            message=message,
        )
    except ValidationError:
        add_flash(
            request,
            "error",
            "Please check the form: we need your name, a valid email address "
            "and a message of at least 10 characters.",
        )
        return _back_to_contact()

    # the endpoint cannot report a delivery failure after the response, but a
    # missing SMTP host is worth catching before anything is queued.
    if not settings.smtp_host:
        logger.warning("contact form submitted but SMTP is not configured")
        add_flash(
            request,
            "warning",
            "The contact form is temporarily unavailable. Please email us "
            f"directly at {settings.email}.",
        )
        return _back_to_contact()

    background_tasks.add_task(_send_contact_message, contact)

    add_flash(
        request,
        "success",
        f"Thanks, {contact.name.title()}! Your message is on its way and we'll reply soon.",
    )
    return _back_to_contact()
