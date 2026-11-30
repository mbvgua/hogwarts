"""
schemas for the public contact form.

the form lives on the homepage and is submitted by anonymous visitors, so the
payload is validated before it is turned into an email.
"""

from pydantic import BaseModel, EmailStr, Field, field_validator


class ContactMessage(BaseModel):
    """an enquiry submitted through the homepage contact form."""

    name: str = Field(min_length=2, max_length=80)
    email: EmailStr
    message: str = Field(min_length=10, max_length=5000)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        # collapse runs of whitespace so a newline cannot leak into the mail
        # headers when the name is used in the subject
        cleaned = " ".join(value.split())

        if len(cleaned) < 2:
            raise ValueError("Please enter your name.")

        return cleaned

    @field_validator("message")
    @classmethod
    def _clean_message(cls, value: str) -> str:
        cleaned = value.strip()

        if len(cleaned) < 10:
            raise ValueError("Please write a little more detail.")

        return cleaned


class EmailError(Exception):
    """base class for contact-email failures."""


class EmailNotConfigured(EmailError):
    """raised when the SMTP settings have not been supplied."""


class EmailDeliveryError(EmailError):
    """raised when the SMTP server rejects or cannot deliver the message."""
