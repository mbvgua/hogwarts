"""
email delivery helpers.

the public contact form is the only part of the site that sends mail. A
submission is validated by the "ContactMessage" schema, rendered into the
branded templates under "templates/emails" and handed to the SMTP server
configured through the "SMTP_*" settings.

delivery is asynchronous through aiosmtplib; the endpoint queues it as a
background task so the visitor is not kept waiting on the mail server.
"""

from __future__ import annotations

import ssl
from email.message import EmailMessage
from email.utils import formataddr
from functools import lru_cache
from pathlib import Path

import aiosmtplib
from jinja2 import Environment, FileSystemLoader, select_autoescape

from src.config import get_settings
from src.schemas.contact import (
    ContactMessage,
    EmailDeliveryError,
    EmailNotConfigured,
)

settings = get_settings()


@lru_cache(maxsize=1)
def _email_environment() -> Environment:
    """
    a dedicated Jinja environment for mail templates.

    it is intentionally separate from the page environment in ``templating.py``:
    email templates do not need the site's filters or globals, and keeping them
    apart means a page filter cannot accidentally change the mail output.
    """

    templates_dir = Path(settings.templates_dir)
    return Environment(
        loader=FileSystemLoader(str(templates_dir / "emails")),
        autoescape=select_autoescape(("html", "xml")),
    )


def _render(
    contact: ContactMessage,
) -> tuple[str, str]:
    """render the plain-text and HTML bodies for a submission."""

    environment = _email_environment()
    context = {
        "name": contact.name,
        "email": str(contact.email),
        "message": contact.message,
        "site_name": settings.app_name,
        "site_email": settings.email,
        "site_phone": settings.phone_number,
    }

    text_body = environment.get_template("contact_message.txt").render(**context)
    html_body = environment.get_template("contact_message.html").render(**context)
    return text_body, html_body


def build_email(
    contact: ContactMessage,
) -> EmailMessage:
    """
    turn a validated contact submission into a multipart email.

    the visitor's address goes on ``Reply-To`` so hitting reply in a mail client
    answers them directly, while ``From`` stays on the configured sending
    address (SMTP servers usually reject a sender the account does not own).
    """

    sender = settings.smtp_from_email or settings.smtp_username

    text_body, html_body = _render(contact)

    message = EmailMessage()
    message["Subject"] = f"[{settings.app_name}] New enquiry from {contact.name}"
    message["From"] = formataddr((settings.app_name, sender))
    message["To"] = settings.email  # official app emails
    message["Reply-To"] = formataddr((contact.name, str(contact.email)))

    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")

    return message


async def send_email(
    message: EmailMessage,
) -> None:
    """
    deliver a prepared message through the configured SMTP server.

    ``EmailNotConfigured`` means the environment is incomplete, while
    ``EmailDeliveryError`` wraps anything the server or network raised. Callers
    can therefore show a useful message without exposing SMTP internals.
    """

    if not settings.smtp_host:
        raise EmailNotConfigured("SMTP_HOST is not set.")

    # port 465 expects TLS from the first byte; 587 and friends negotiate it
    # with STARTTLS after the initial handshake.
    use_tls = settings.smtp_port == 465
    start_tls = settings.smtp_use_tls and not use_tls

    try:

        await aiosmtplib.send(
            message,
            hostname=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_username,
            password=settings.smtp_password.get_secret_value(),
            use_tls=use_tls,
            start_tls=start_tls,
        )

    except (aiosmtplib.SMTPException, OSError) as exc:
        raise EmailDeliveryError("The mail server rejected the message.") from exc


async def send_contact_message(
    contact: ContactMessage,
) -> None:
    """render and send a contact submission in one call."""

    await send_email(build_email(contact))
