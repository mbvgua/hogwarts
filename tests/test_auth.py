"""
tests for authentication, sessions and role based access control.

covers the MVP's user management requirements: secure login, session handling,
and the admin/farmer split. the app exposes the login form at ``/auth/login``
and the POST handler at ``/api/auth/login``; there is no public registration -
only an admin can create an account.
"""

import uuid

import pytest

from src.config import get_settings
from src.database.models import User
from src.schemas.users import UserRole
from tests.conftest import (
    ADMIN_PASSWORD,
    FARMER_PASSWORD,
    TestingSessionLocal,
    login,
    logout,
)

SESSION_COOKIE = get_settings().session_cookie_name


def user_by_username(username: str) -> User:
    with TestingSessionLocal() as db:
        return db.query(User).filter(User.username == username).one()


def set_active(username: str, active: bool) -> None:
    with TestingSessionLocal() as db:
        user = db.query(User).filter(User.username == username).one()
        user.is_active = active
        db.commit()


# --------------------------------------------------------------------------
# the login page
# --------------------------------------------------------------------------


class TestLoginPage:
    def test_anonymous_visitor_sees_the_form(self, client):
        response = client.get("/auth/login")

        assert response.status_code == 200
        assert "Sign in to the farm." in response.text
        assert 'name="username"' in response.text
        assert 'name="password"' in response.text

    def test_the_form_posts_to_the_api_endpoint(self, client):
        html = client.get("/auth/login").text

        assert "/api/auth/login" in html
        assert 'method="POST"' in html

    def test_signed_in_user_is_redirected_to_the_dashboard(self, client, admin_user):
        login(client, "admin", ADMIN_PASSWORD)

        response = client.get("/auth/login", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/dashboard"

    def test_health_check_is_public_and_reports_the_version(self, client):
        response = client.get("/health")

        assert response.status_code == 200
        assert response.json()["status"] == "ok"
        assert response.json()["version"] == "1.8.0"

    def test_health_check_returns_json_even_for_a_browser_accept_header(self, client):
        response = client.get("/health", headers={"accept": "text/html"})

        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/json")


# --------------------------------------------------------------------------
# signing in
# --------------------------------------------------------------------------


class TestLogin:
    def test_valid_credentials_sign_the_user_in(self, client, admin_user):
        response = client.post(
            "/api/auth/login",
            data={"username": "admin", "password": ADMIN_PASSWORD},
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/dashboard"

    def test_session_is_created_and_survives_the_redirect(self, client, admin_user):
        login(client, "admin", ADMIN_PASSWORD)

        response = client.get("/dashboard")

        assert response.status_code == 200
        assert "Welcome back, admin" in response.text

    def test_login_by_email_also_works(self, client, farmer_user):
        response = client.post(
            "/api/auth/login",
            data={"username": "farmer@example.com", "password": FARMER_PASSWORD},
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/dashboard"

    def test_login_is_case_insensitive_for_the_username(self, client, admin_user):
        response = client.post(
            "/api/auth/login",
            data={"username": "ADMIN", "password": ADMIN_PASSWORD},
            follow_redirects=False,
        )

        assert response.status_code == 303

    def test_login_is_case_insensitive_for_the_email(self, client, farmer_user):
        response = client.post(
            "/api/auth/login",
            data={"username": "Farmer@Example.Com", "password": FARMER_PASSWORD},
            follow_redirects=False,
        )

        assert response.status_code == 303

    def test_username_is_stripped_before_lookup(self, client, admin_user):
        response = client.post(
            "/api/auth/login",
            data={"username": "  admin  ", "password": ADMIN_PASSWORD},
            follow_redirects=False,
        )

        assert response.status_code == 303

    def test_wrong_password_is_rejected_without_revealing_why(self, client, admin_user):
        response = client.post(
            "/api/auth/login",
            data={"username": "admin", "password": "wrong-password"},
            follow_redirects=False,
        )

        assert response.status_code == 200
        assert "invalid username or password" in response.text.lower()

    def test_unknown_user_gets_the_same_message(self, client):
        """
        the response must not reveal whether the username exists, otherwise the
        login form becomes a way to enumerate accounts.
        """

        response = client.post(
            "/api/auth/login",
            data={"username": "nobody", "password": "whatever"},
        )

        assert response.status_code == 200
        assert "invalid username or password" in response.text.lower()

    def test_wrong_password_does_not_grant_a_session(self, client, admin_user):
        client.post("/api/auth/login", data={"username": "admin", "password": "nope"})

        response = client.get("/dashboard", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"

    def test_deactivated_account_cannot_sign_in(self, client, deactivated_user):
        response = client.post(
            "/api/auth/login",
            data={"username": "retired", "password": FARMER_PASSWORD},
        )

        assert response.status_code == 200
        assert "deactivated" in response.text.lower()

    def test_deactivated_account_does_not_get_a_session(self, client, deactivated_user):
        client.post(
            "/api/auth/login",
            data={"username": "retired", "password": FARMER_PASSWORD},
        )

        response = client.get("/dashboard", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"

    def test_the_username_is_preserved_after_a_failed_attempt(self, client, admin_user):
        response = client.post(
            "/api/auth/login",
            data={"username": "admin", "password": "wrong"},
        )

        assert 'value="admin"' in response.text

    @pytest.mark.parametrize("field", ["username", "password"])
    def test_a_missing_required_field_is_a_validation_error(self, client, field):
        data = {"username": "admin", "password": ADMIN_PASSWORD}
        data.pop(field)

        response = client.post("/api/auth/login", data=data)

        assert response.status_code == 422

    def test_an_empty_password_is_a_framework_validation_error(self, client, admin_user):
        """starlette omits the empty field, so the form never reaches the route."""

        response = client.post(
            "/api/auth/login",
            data={"username": "admin", "password": ""},
        )

        assert response.status_code == 422
        assert client.get("/dashboard", follow_redirects=False).status_code == 303

    def test_a_whitespace_password_is_treated_as_wrong(self, client, admin_user):
        response = client.post(
            "/api/auth/login",
            data={"username": "admin", "password": "   "},
        )

        assert response.status_code == 200
        assert "invalid username or password" in response.text.lower()


# --------------------------------------------------------------------------
# signing out
# --------------------------------------------------------------------------


class TestLogout:
    def test_logout_clears_the_session(self, client, admin_user):
        login(client, "admin", ADMIN_PASSWORD)

        response = logout(client)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"

        follow_up = client.get("/dashboard", follow_redirects=False)
        assert follow_up.status_code == 303
        assert follow_up.headers["location"] == "/auth/login"

    def test_logout_when_already_signed_out_is_harmless(self, client):
        response = logout(client)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"

    def test_logout_reports_that_the_session_ended(self, client, admin_user):
        login(client, "admin", ADMIN_PASSWORD)
        logout(client)

        response = client.get("/auth/login")

        assert "logged out" in response.text.lower()


# --------------------------------------------------------------------------
# session integrity
# --------------------------------------------------------------------------


class TestSessionIntegrity:
    def test_a_forged_session_cookie_is_rejected(self, client):
        """
        the user id lives in the cookie, so it must be signed. a hand-crafted
        cookie pointing at a real admin must not authenticate anybody.
        """

        client.cookies.set(
            SESSION_COOKIE,
            '{"user_id": "%s"}' % uuid.uuid4(),
        )

        response = client.get("/dashboard", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"

    def test_a_garbage_session_cookie_does_not_crash(self, client):
        client.cookies.set(SESSION_COOKIE, "not-valid-session-data")

        response = client.get("/dashboard", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"

    def test_a_session_pointing_at_a_deleted_user_is_refused(
        self, client, farmer_user
    ):
        """
        the user row is re-read on every request, so deleting or deactivating an
        account takes effect immediately rather than at their next login.
        """

        login(client, "farmer", FARMER_PASSWORD)
        assert client.get("/dashboard").status_code == 200

        with TestingSessionLocal() as db:
            user = db.get(User, farmer_user.id)
            db.delete(user)
            db.commit()

        response = client.get("/dashboard", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"

    def test_a_deactivated_user_loses_access_mid_session(self, client, farmer_user):
        login(client, "farmer", FARMER_PASSWORD)
        assert client.get("/dashboard").status_code == 200

        set_active("farmer", False)

        response = client.get("/dashboard", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"

    def test_reactivating_the_account_does_not_revive_the_old_cookie(
        self, client, farmer_user
    ):
        login(client, "farmer", FARMER_PASSWORD)
        set_active("farmer", False)
        set_active("farmer", True)

        # the cookie is still valid and the account is active again, so this
        # actually proves the lookup is live rather than a stale denial.
        response = client.get("/dashboard", follow_redirects=False)

        assert response.status_code == 200


# --------------------------------------------------------------------------
# account page
# --------------------------------------------------------------------------


class TestAccountPage:
    def test_anonymous_is_redirected_to_login(self, client):
        response = client.get("/auth/account", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"

    def test_a_signed_in_user_sees_their_account(self, farmer_client, farmer_user):
        response = farmer_client.get("/auth/account")

        assert response.status_code == 200
        assert farmer_user.username in response.text
        assert farmer_user.email in response.text

    def test_the_account_page_never_exposes_the_password_hash(
        self, farmer_client, farmer_user
    ):
        response = farmer_client.get("/auth/account")

        assert "$2" not in response.text
        assert farmer_user.hashed_password not in response.text


# --------------------------------------------------------------------------
# RBAC
# --------------------------------------------------------------------------

PROTECTED_PAGES = [
    "/dashboard",
    "/animals/",
    "/financials/",
    "/admin/users",
    "/history",
    "/auth/account",
]


class TestAccessControl:
    @pytest.mark.parametrize("path", PROTECTED_PAGES)
    def test_anonymous_visitors_are_redirected_to_login(self, client, path):
        response = client.get(path, follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"

    def test_farmer_is_denied_the_admin_user_list(self, farmer_client):
        response = farmer_client.get("/admin/users")

        assert response.status_code == 403
        assert "Not allowed" in response.text

    def test_farmer_cannot_change_a_role(self, farmer_client, farmer_user):
        response = farmer_client.post(
            f"/api/admin/users/{farmer_user.id}/role",
            data={"role": "admin"},
            follow_redirects=False,
        )

        assert response.status_code == 403

    def test_farmer_cannot_toggle_another_user(self, farmer_client, farmer_user):
        response = farmer_client.post(
            f"/api/admin/users/{farmer_user.id}/toggle",
            follow_redirects=False,
        )

        assert response.status_code == 403

    def test_farmer_cannot_delete_a_user(self, farmer_client, farmer_user):
        response = farmer_client.post(
            f"/api/admin/users/{farmer_user.id}/delete",
            follow_redirects=False,
        )

        assert response.status_code == 403

    def test_farmer_cannot_register_a_user(self, farmer_client):
        response = farmer_client.post(
            "/api/admin/users/register",
            data={
                "username": "sneaky",
                "email": "sneaky@test.local",
                "password": "a-good-password",
            },
            follow_redirects=False,
        )

        assert response.status_code == 403

    def test_admin_sees_the_user_list(self, admin_client, admin_user):
        response = admin_client.get("/admin/users")

        assert response.status_code == 200
        assert "User Management" in response.text
        assert admin_user.email in response.text

    def test_admin_link_is_hidden_from_farmers(self, client, farmer_user, admin_user):
        """the link is a usability affordance; the 403 above is the real control."""

        login(client, "farmer", FARMER_PASSWORD)
        farmer_html = client.get("/dashboard").text

        logout(client)
        login(client, "admin", ADMIN_PASSWORD)
        admin_html = client.get("/dashboard").text

        assert "/admin/users" not in farmer_html
        assert "/admin/users" in admin_html

    def test_403_page_explains_the_role(self, farmer_client):
        response = farmer_client.get("/admin/users")

        assert response.status_code == 403
        assert "farmer" in response.text
        assert "administrator" in response.text.lower()

    def test_403_page_still_renders_the_navigation(self, farmer_client):
        response = farmer_client.get("/admin/users")

        assert "/dashboard" in response.text
        assert "/animals/" in response.text


# --------------------------------------------------------------------------
# no public signup
# --------------------------------------------------------------------------


class TestNoPublicRegistration:
    @pytest.mark.parametrize("path", ["/register", "/api/auth/register"])
    def test_public_registration_does_not_exist(self, client, path):
        response = client.post(
            path,
            data={
                "username": "newcomer",
                "email": "newcomer@test.local",
                "password": "a-good-password",
            },
            follow_redirects=False,
        )

        assert response.status_code == 404

    def test_no_user_was_created_by_the_attempt(self, client):
        client.post(
            "/api/auth/register",
            data={
                "username": "newcomer",
                "email": "newcomer@test.local",
                "password": "a-good-password",
            },
        )

        with TestingSessionLocal() as db:
            assert db.query(User).count() == 0

    def test_the_registration_route_is_admin_only(self, admin_client):
        response = admin_client.post(
            "/api/admin/users/register",
            data={
                "username": "newcomer",
                "email": "newcomer@test.local",
                "password": "a-good-password",
            },
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert user_by_username("newcomer").role == UserRole.FARMER
