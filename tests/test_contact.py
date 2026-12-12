"""
tests for the public contact form and its email delivery.

the contact form is the only write on the landing page. a submission is
validated, then handed to a background task so the visitor is not kept waiting
on the mail server. these tests cover the happy path, every validation edge,
the unconfigured-SMTP fallback, a delivery failure that can only be logged, and
the message that is finally handed to the mail server.
"""

import logging
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

import src.api.home as home_api
import src.utils.emails as emails
from src.config import get_settings
from src.schemas.contact import (
    ContactMessage,
    EmailDeliveryError,
    EmailNotConfigured,
)
from tests.conftest import run_async

REAL_SETTINGS = get_settings()

VALID_PAYLOAD = {
    "name": "  Jane   Doe ",
    "email": "jane@example.com",
    "message": "  I run 20 sows and want better feed records.  ",
}

CLEAN_MESSAGE = "I run 20 sows and want better feed records."


def configured(**overrides) -> SimpleNamespace:
    """stand-in settings with a working SMTP host."""

    values = {
        "smtp_host": "smtp.test.local",
        "smtp_port": 587,
        "smtp_username": "mailer",
        "smtp_password": SecretStr("smtp-secret"),
        "smtp_from_email": "noreply@test.local",
        "smtp_use_tls": True,
        "email": "owner@test.local",
        "app_name": "Sowcrates",
        "phone_number": "0700 000 000",
        "templates_dir": str(REAL_SETTINGS.templates_dir),
    }
    values.update(overrides)

    return SimpleNamespace(**values)


# --------------------------------------------------------------------------
# the homepage form
# --------------------------------------------------------------------------


class TestHomepageForm:
    def test_the_form_posts_to_the_contact_endpoint(self, client):
        response = client.get("/")

        assert response.status_code == 200
        assert "/api/contact" in response.text
        assert 'method="post"' in response.text

    def test_the_form_has_the_expected_fields(self, client):
        html = client.get("/").text

        assert 'name="name"' in html
        assert 'name="email"' in html
        assert 'name="message"' in html
        assert 'minlength="10"' in html

    def test_get_is_not_allowed(self, client):
        response = client.get("/api/contact")

        assert response.status_code == 405


# --------------------------------------------------------------------------
# validating submissions
# --------------------------------------------------------------------------


class TestValidation:
    @pytest.fixture(autouse=True)
    def _configure_and_record(self, monkeypatch):
        """valid submissions should be queued, so record what reaches the task."""

        monkeypatch.setattr(home_api, "settings", configured())
        self.sent: list[ContactMessage] = []

        async def fake_send(contact: ContactMessage) -> None:
            self.sent.append(contact)

        monkeypatch.setattr(home_api, "send_contact_message", fake_send)

    def test_a_valid_submission_is_queued(self, client):
        response = client.post(
            "/api/contact", data=VALID_PAYLOAD, follow_redirects=False
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/#contact"
        assert len(self.sent) == 1
        assert self.sent[0].name == "Jane Doe"
        assert self.sent[0].email == "jane@example.com"
        assert self.sent[0].message == CLEAN_MESSAGE

    def test_the_confirmation_uses_the_cleaned_name(self, client):
        client.post("/api/contact", data=VALID_PAYLOAD, follow_redirects=False)

        response = client.get("/")

        assert "Thanks, Jane Doe!" in response.text
        assert "on its way" in response.text

    def test_whitespace_is_collapsed_in_the_name(self, client):
        client.post(
            "/api/contact",
            data={**VALID_PAYLOAD, "name": "  Jane \n  Doe  "},
            follow_redirects=False,
        )

        assert self.sent[0].name == "Jane Doe"

    def test_the_message_is_stripped(self, client):
        client.post(
            "/api/contact",
            data={**VALID_PAYLOAD, "message": "   " + CLEAN_MESSAGE + "   "},
            follow_redirects=False,
        )

        assert self.sent[0].message == CLEAN_MESSAGE

    def test_the_email_is_normalised_display_form(self, client):
        client.post(
            "/api/contact",
            data={**VALID_PAYLOAD, "email": "  Jane@Example.COM  "},
            follow_redirects=False,
        )

        # pydantic normalises the domain to lower case but keeps the local part
        assert str(self.sent[0].email) == "Jane@example.com"

    @pytest.mark.parametrize(
        "payload",
        [
            {**VALID_PAYLOAD, "email": "not-an-email"},
            {**VALID_PAYLOAD, "email": "missing@tld"},
            {**VALID_PAYLOAD, "email": ""},
            {**VALID_PAYLOAD, "name": ""},
            {**VALID_PAYLOAD, "name": " a "},
            {**VALID_PAYLOAD, "message": ""},
            {**VALID_PAYLOAD, "message": "too short"},
            {**VALID_PAYLOAD, "message": "   " + "x" * 9 + "   "},
            {**VALID_PAYLOAD, "name": "x" * 81},
            {**VALID_PAYLOAD, "message": "x" * 5001},
        ],
    )
    def test_a_bad_payload_is_rejected_and_not_sent(self, client, payload):
        response = client.post(
            "/api/contact", data=payload, follow_redirects=False
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/#contact"
        assert self.sent == []

        page = client.get("/")
        assert "Please check the form" in page.text

    def test_a_missing_field_is_a_validation_error_not_a_422(self, client):
        """
        the endpoint declares every form field with a default, so an omitted
        field reaches pydantic as "" and gets the friendly flash instead of
        FastAPI's raw 422 page.
        """

        response = client.post(
            "/api/contact",
            data={"email": "jane@example.com", "message": CLEAN_MESSAGE},
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert self.sent == []

    def test_a_newline_cannot_leak_into_the_subject(self, client):
        client.post(
            "/api/contact",
            data={**VALID_PAYLOAD, "name": "Jane\r\nBcc: evil@example.com"},
            follow_redirects=False,
        )

        assert "\n" not in self.sent[0].name
        assert "\r" not in self.sent[0].name

    def test_validity_does_not_depend_on_smtp_being_configured(
        self, client, monkeypatch
    ):
        """
        with no SMTP host the endpoint reports unavailability before it ever
        queues the task, so nothing is sent and no pydantic error is shown.
        """

        monkeypatch.setattr(
            home_api, "settings", configured(smtp_host="", email="owner@test.local")
        )

        response = client.post(
            "/api/contact", data=VALID_PAYLOAD, follow_redirects=True
        )

        assert self.sent == []
        assert "temporarily unavailable" in response.text
        assert "owner@test.local" in response.text


# --------------------------------------------------------------------------
# no SMTP configured
# --------------------------------------------------------------------------


class TestUnconfiguredSmtp:
    def test_the_form_reports_unavailability(self, client, monkeypatch):
        monkeypatch.setattr(
            home_api, "settings", configured(smtp_host="", email="owner@test.local")
        )

        response = client.post(
            "/api/contact", data=VALID_PAYLOAD, follow_redirects=True
        )

        assert response.status_code == 200
        assert "temporarily unavailable" in response.text
        assert "owner@test.local" in response.text

    def test_nothing_is_queued(self, client, monkeypatch):
        monkeypatch.setattr(home_api, "settings", configured(smtp_host=""))
        sent: list[ContactMessage] = []

        async def fake_send(contact: ContactMessage) -> None:
            sent.append(contact)

        monkeypatch.setattr(home_api, "send_contact_message", fake_send)

        client.post("/api/contact", data=VALID_PAYLOAD, follow_redirects=False)

        assert sent == []

    def test_the_failure_is_logged(self, client, monkeypatch, caplog):
        monkeypatch.setattr(home_api, "settings", configured(smtp_host=""))

        with caplog.at_level(logging.WARNING, logger="src.api.home"):
            client.post("/api/contact", data=VALID_PAYLOAD, follow_redirects=False)

        assert "SMTP is not configured" in caplog.text

    def test_an_invalid_payload_is_reported_before_the_smtp_warning(self, client):
        """
        a visitor who mistyped their email should be told to fix the form, not
        that the mailbox is unavailable.
        """

        response = client.post(
            "/api/contact",
            data={**VALID_PAYLOAD, "email": "nope"},
            follow_redirects=True,
        )

        assert "Please check the form" in response.text
        assert "temporarily unavailable" not in response.text


# --------------------------------------------------------------------------
# delivery failures happen after the response
# --------------------------------------------------------------------------


class TestBackgroundDelivery:
    def test_a_delivery_failure_is_logged_not_shown(self, client, monkeypatch, caplog):
        monkeypatch.setattr(home_api, "settings", configured())

        async def failing_send(contact: ContactMessage) -> None:
            raise EmailDeliveryError("the server rejected the message")

        monkeypatch.setattr(home_api, "send_contact_message", failing_send)

        with caplog.at_level(logging.ERROR, logger="src.api.home"):
            response = client.post(
                "/api/contact", data=VALID_PAYLOAD, follow_redirects=False
            )

        # the visitor already has their response; the failure cannot change it
        assert response.status_code == 303
        assert response.headers["location"] == "/#contact"
        assert "contact email delivery failed" in caplog.text

    def test_the_visitor_still_sees_the_success_message(self, client, monkeypatch):
        monkeypatch.setattr(home_api, "settings", configured())

        async def failing_send(contact: ContactMessage) -> None:
            raise EmailDeliveryError("boom")

        monkeypatch.setattr(home_api, "send_contact_message", failing_send)

        client.post("/api/contact", data=VALID_PAYLOAD, follow_redirects=False)
        page = client.get("/")

        assert "Thanks, Jane Doe!" in page.text

    def test_a_delivery_failure_does_not_escape_as_a_500(self, client, monkeypatch):
        monkeypatch.setattr(home_api, "settings", configured())

        async def failing_send(contact: ContactMessage) -> None:
            raise EmailDeliveryError("boom")

        monkeypatch.setattr(home_api, "send_contact_message", failing_send)

        response = client.post(
            "/api/contact", data=VALID_PAYLOAD, follow_redirects=False
        )

        assert response.status_code == 303


# --------------------------------------------------------------------------
# building the email
# --------------------------------------------------------------------------


class TestBuildEmail:
    def make_contact(self, **overrides) -> ContactMessage:
        values = {
            "name": "Jane Doe",
            "email": "jane@example.com",
            "message": CLEAN_MESSAGE,
        }
        values.update(overrides)

        return ContactMessage(**values)

    def test_headers_and_recipient(self):
        message = emails.build_email(self.make_contact())

        assert message["Subject"] == "[Sowcrates] New enquiry from Jane Doe"
        assert str(message["To"]) == REAL_SETTINGS.email
        assert str(message["Reply-To"]) == "Jane Doe <jane@example.com>"
        assert "Sowcrates" in str(message["From"])

    def test_the_sender_prefers_the_from_address(self, monkeypatch):
        monkeypatch.setattr(
            emails,
            "settings",
            configured(
                smtp_from_email="noreply@test.local",
                smtp_username="mailer",
            ),
        )
        emails._email_environment.cache_clear()

        message = emails.build_email(self.make_contact())

        assert str(message["From"]) == "Sowcrates <noreply@test.local>"

    def test_the_sender_falls_back_to_the_username(self, monkeypatch):
        monkeypatch.setattr(
            emails,
            "settings",
            configured(smtp_from_email="", smtp_username="mailer"),
        )
        emails._email_environment.cache_clear()

        message = emails.build_email(self.make_contact())

        assert str(message["From"]) == "Sowcrates <mailer>"

    def test_both_bodies_are_present(self):
        message = emails.build_email(self.make_contact())

        assert message.is_multipart()

        text = message.get_body(preferencelist=("plain",)).get_content()
        html = message.get_body(preferencelist=("html",)).get_content()

        assert "NEW ENQUIRY FROM Jane Doe" in text
        assert CLEAN_MESSAGE in text
        assert "Jane Doe" in html
        assert CLEAN_MESSAGE in html
        assert REAL_SETTINGS.email in text

    def test_html_is_escaped(self):
        contact = self.make_contact(
            name="Jane <script>alert(1)</script>",
            message="Hello <b>there</b>, I run 20 sows and need better records.",
        )

        html = (
            emails.build_email(contact)
            .get_body(preferencelist=("html",))
            .get_content()
        )

        assert "<script>" not in html
        assert "&lt;script&gt;" in html
        assert "<b>there</b>" not in html

    def test_the_reply_to_uses_the_visitors_name_and_address(self):
        message = emails.build_email(
            self.make_contact(name="Mary Otieno", email="mary@example.com")
        )

        assert str(message["Reply-To"]) == "Mary Otieno <mary@example.com>"


# --------------------------------------------------------------------------
# sending the email
# --------------------------------------------------------------------------


class TestSendEmail:
    def test_a_missing_host_raises_not_configured(self, monkeypatch):
        monkeypatch.setattr(emails, "settings", configured(smtp_host=""))

        message = emails.build_email(
            ContactMessage(
                name="Jane Doe",
                email="jane@example.com",
                message=CLEAN_MESSAGE,
            )
        )

        with pytest.raises(EmailNotConfigured):
            run_async(emails.send_email(message))

    def test_a_server_error_is_wrapped(self, monkeypatch):
        monkeypatch.setattr(emails, "settings", configured())
        sent_calls: list[dict] = []

        async def failing_send(message, **kwargs):
            sent_calls.append(kwargs)
            raise OSError("connection refused")

        monkeypatch.setattr(emails.aiosmtplib, "send", failing_send)

        message = emails.build_email(
            ContactMessage(
                name="Jane Doe",
                email="jane@example.com",
                message=CLEAN_MESSAGE,
            )
        )

        with pytest.raises(EmailDeliveryError):
            run_async(emails.send_email(message))

        assert len(sent_calls) == 1

    def test_a_smtp_exception_is_wrapped(self, monkeypatch):
        import aiosmtplib

        monkeypatch.setattr(emails, "settings", configured())

        async def failing_send(message, **kwargs):
            raise aiosmtplib.SMTPException("rejected")

        monkeypatch.setattr(emails.aiosmtplib, "send", failing_send)

        message = emails.build_email(
            ContactMessage(
                name="Jane Doe",
                email="jane@example.com",
                message=CLEAN_MESSAGE,
            )
        )

        with pytest.raises(EmailDeliveryError):
            run_async(emails.send_email(message))

    def test_port_465_uses_tls_from_the_first_byte(self, monkeypatch):
        monkeypatch.setattr(emails, "settings", configured(smtp_port=465))
        captured: dict = {}

        async def capture(message, **kwargs):
            captured.update(kwargs)

        monkeypatch.setattr(emails.aiosmtplib, "send", capture)

        message = emails.build_email(
            ContactMessage(
                name="Jane Doe",
                email="jane@example.com",
                message=CLEAN_MESSAGE,
            )
        )
        run_async(emails.send_email(message))

        assert captured["use_tls"] is True
        assert captured["start_tls"] is False
        assert captured["hostname"] == "smtp.test.local"
        assert captured["port"] == 465
        assert captured["password"] == "smtp-secret"

    def test_port_587_negotiates_starttls(self, monkeypatch):
        monkeypatch.setattr(
            emails, "settings", configured(smtp_port=587, smtp_use_tls=True)
        )
        captured: dict = {}

        async def capture(message, **kwargs):
            captured.update(kwargs)

        monkeypatch.setattr(emails.aiosmtplib, "send", capture)

        message = emails.build_email(
            ContactMessage(
                name="Jane Doe",
                email="jane@example.com",
                message=CLEAN_MESSAGE,
            )
        )
        run_async(emails.send_email(message))

        assert captured["use_tls"] is False
        assert captured["start_tls"] is True

    def test_starttls_can_be_switched_off(self, monkeypatch):
        monkeypatch.setattr(
            emails, "settings", configured(smtp_port=587, smtp_use_tls=False)
        )
        captured: dict = {}

        async def capture(message, **kwargs):
            captured.update(kwargs)

        monkeypatch.setattr(emails.aiosmtplib, "send", capture)

        message = emails.build_email(
            ContactMessage(
                name="Jane Doe",
                email="jane@example.com",
                message=CLEAN_MESSAGE,
            )
        )
        run_async(emails.send_email(message))

        assert captured["start_tls"] is False

    def test_send_contact_message_builds_and_sends(self, monkeypatch):
        monkeypatch.setattr(emails, "settings", configured())
        sent: list = []

        async def capture(message) -> None:
            sent.append(message)

        monkeypatch.setattr(emails, "send_email", capture)
        emails._email_environment.cache_clear()

        contact = ContactMessage(
            name="Jane Doe",
            email="jane@example.com",
            message=CLEAN_MESSAGE,
        )
        run_async(emails.send_contact_message(contact))

        assert len(sent) == 1
        assert sent[0]["Subject"] == "[Sowcrates] New enquiry from Jane Doe"


# --------------------------------------------------------------------------
# the schema itself
# --------------------------------------------------------------------------


class TestContactMessageSchema:
    def test_it_cleans_the_name_and_message(self):
        contact = ContactMessage(
            name="  Jane   Doe  ",
            email="jane@example.com",
            message="  Please contact me.  ",
        )

        assert contact.name == "Jane Doe"
        assert contact.message == "Please contact me."

    def test_a_one_character_name_is_rejected(self):
        with pytest.raises(ValueError):
            ContactMessage(
                name="J",
                email="jane@example.com",
                message=CLEAN_MESSAGE,
            )

    def test_a_whitespace_only_name_is_rejected(self):
        with pytest.raises(ValueError):
            ContactMessage(
                name="   ",
                email="jane@example.com",
                message=CLEAN_MESSAGE,
            )

    def test_a_short_message_is_rejected(self):
        with pytest.raises(ValueError):
            ContactMessage(
                name="Jane Doe",
                email="jane@example.com",
                message="short",
            )

    def test_the_minimum_message_length_is_ten(self):
        contact = ContactMessage(
            name="Jane Doe",
            email="jane@example.com",
            message="1234567890",
        )

        assert contact.message == "1234567890"
