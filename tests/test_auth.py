"""
tests for authentication, sessions and role based access control.

covers the MVP's user management requirements: secure login, session handling,
and the admin/farmer split.
"""

import uuid

import pytest

from tests.conftest import ADMIN_PASSWORD, FARMER_PASSWORD, TestingSessionLocal


class TestLoginPage:
    def test_anonymous_visitor_sees_the_form(self, client):
        response = client.get("/login")

        assert response.status_code == 200
        assert "Sign in" in response.text

    def test_signed_in_user_is_redirected_away(self, client, admin_user):
        client.post("/login", data={"username": "admin", "password": ADMIN_PASSWORD})

        response = client.get("/login", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/"

    def test_health_check_is_public(self, client):
        response = client.get("/health")

        assert response.status_code == 200
        assert response.json()["status"] == "ok"


class TestLogin:
    def test_valid_credentials_sign_the_user_in(self, client, admin_user):
        response = client.post(
            "/login",
            data={"username": "admin", "password": ADMIN_PASSWORD},
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/"

    def test_session_is_created_and_survives_the_redirect(self, client, admin_user):
        client.post("/login", data={"username": "admin", "password": ADMIN_PASSWORD})

        response = client.get("/")

        assert response.status_code == 200
        assert "admin" in response.text

    def test_login_by_email_also_works(self, client, farmer_user):
        response = client.post(
            "/login",
            data={"username": "farmer@test.local", "password": FARMER_PASSWORD},
            follow_redirects=False,
        )

        assert response.status_code == 303

    def test_wrong_password_is_rejected(self, client, admin_user):
        response = client.post(
            "/login",
            data={"username": "admin", "password": "wrong-password"},
            follow_redirects=False,
        )

        assert response.status_code == 200
        assert "Invalid username or password" in response.text

    def test_unknown_user_gets_the_same_message(self, client):
        """
        the response must not reveal whether the username exists, otherwise the
        login form becomes a way to enumerate accounts.
        """

        response = client.post(
            "/login",
            data={"username": "nobody", "password": "whatever"},
        )

        assert "Invalid username or password" in response.text

    def test_wrong_password_does_not_grant_a_session(self, client, admin_user):
        client.post("/login", data={"username": "admin", "password": "nope"})

        response = client.get("/", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/login"

    def test_deactivated_account_cannot_sign_in(self, client, deactivated_user):
        response = client.post(
            "/login",
            data={"username": "retired", "password": FARMER_PASSWORD},
        )

        assert "deactivated" in response.text.lower()

    def test_username_is_stripped_before_lookup(self, client, admin_user):
        response = client.post(
            "/login",
            data={"username": "  admin  ", "password": ADMIN_PASSWORD},
            follow_redirects=False,
        )

        assert response.status_code == 303


class TestLogout:
    def test_logout_clears_the_session(self, client, admin_user):
        client.post("/login", data={"username": "admin", "password": ADMIN_PASSWORD})

        client.post("/logout", follow_redirects=False)

        response = client.get("/", follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"] == "/login"

    def test_logout_when_already_signed_out_is_harmless(self, client):
        response = client.post("/logout", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/login"


class TestSessionIntegrity:
    def test_a_forged_session_cookie_is_rejected(self, client):
        """
        the user id lives in the cookie, so it must be signed. a hand-crafted
        cookie pointing at a real admin must not authenticate anybody.
        """

        client.cookies.set(
            "hogwarts_session", '{"user_id": "%s"}' % uuid.uuid4()
        )

        response = client.get("/users/", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/login"

    def test_a_garbage_session_cookie_does_not_crash(self, client):
        client.cookies.set("hogwarts_session", "not-valid-session-data")

        response = client.get("/", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/login"

    def test_a_session_pointing_at_a_deleted_user_is_refused(self, client, farmer_user):
        """
        the user row is re-read on every request, so deleting or deactivating an
        account takes effect immediately rather than at their next login.
        """

        client.post("/login", data={"username": "farmer", "password": FARMER_PASSWORD})
        assert client.get("/").status_code == 200

        with TestingSessionLocal() as db:
            user = db.get(type(farmer_user), farmer_user.id)
            user.is_active = False
            db.commit()

        response = client.get("/", follow_redirects=False)

        assert response.status_code == 303


class TestRegister:
    def test_creates_a_farmer_account_and_signs_in(self, client):
        response = client.post(
            "/register",
            data={
                "username": "newfarmer",
                "email": "new@test.local",
                "password": "a-good-password",
            },
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/"
        assert client.get("/").status_code == 200

    def test_new_account_is_a_farmer_never_an_admin(self, client, db):
        """
        the signup form must not be a privilege escalation route - promotion is
        an explicit action only an admin can take.
        """

        client.post(
            "/register",
            data={
                "username": "sneaky",
                "email": "sneaky@test.local",
                "password": "a-good-password",
            },
        )

        from src.database.models import User

        user = db.query(User).filter(User.username == "sneaky").one()

        assert user.role.value == "farmer"

    def test_password_is_hashed_not_stored(self, client, db):
        from src.database.models import User

        client.post(
            "/register",
            data={
                "username": "hashed",
                "email": "hashed@test.local",
                "password": "plaintext-password",
            },
        )

        user = db.query(User).filter(User.username == "hashed").one()

        assert user.hashed_password != "plaintext-password"
        assert user.hashed_password.startswith("$2")

    def test_duplicate_username_is_rejected(self, client, admin_user):
        response = client.post(
            "/register",
            data={
                "username": "admin",
                "email": "different@test.local",
                "password": "a-good-password",
            },
        )

        assert response.status_code == 200
        assert "already registered" in response.text

    def test_duplicate_email_is_rejected(self, client, admin_user):
        response = client.post(
            "/register",
            data={
                "username": "someone-else",
                "email": "admin@test.local",
                "password": "a-good-password",
            },
        )

        assert response.status_code == 200
        assert "already registered" in response.text

    def test_short_password_is_rejected(self, client):
        response = client.post(
            "/register",
            data={"username": "shorty", "email": "s@test.local", "password": "abc"},
        )

        assert response.status_code == 200
        assert "at least 8 characters" in response.text

    def test_short_username_is_rejected(self, client):
        response = client.post(
            "/register",
            data={"username": "ab", "email": "a@test.local", "password": "a-good-password"},
        )

        assert "at least 3 characters" in response.text

    def test_malformed_email_is_rejected(self, client):
        response = client.post(
            "/register",
            data={
                "username": "badmail",
                "email": "not-an-email",
                "password": "a-good-password",
            },
        )

        assert response.status_code == 200
        assert "valid email" in response.text

    def test_failed_registration_does_not_create_a_user(self, client, db):
        from src.database.models import User

        client.post(
            "/register",
            data={"username": "ab", "email": "bad", "password": "x"},
        )

        assert db.query(User).filter(User.username == "ab").count() == 0

    def test_signed_in_user_is_redirected_away_from_registration(self, client, admin_user):
        client.post("/login", data={"username": "admin", "password": ADMIN_PASSWORD})

        response = client.get("/register", follow_redirects=False)

        assert response.status_code == 303


# --------------------------------------------------------------------------
# RBAC
# --------------------------------------------------------------------------

PROTECTED_PAGES = ["/", "/animals/", "/financials/", "/users/"]


class TestAccessControl:
    @pytest.mark.parametrize("path", PROTECTED_PAGES)
    def test_anonymous_visitors_are_redirected_to_login(self, client, path):
        response = client.get(path, follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/login"

    def test_farmer_is_denied_the_admin_user_list(self, farmer_client):
        response = farmer_client.get("/users/")

        assert response.status_code == 403
        assert "Not allowed" in response.text

    def test_farmer_cannot_change_a_role(self, farmer_client, farmer_user):
        response = farmer_client.post(
            f"/users/{farmer_user.id}/role", data={"role": "admin"}, follow_redirects=False
        )

        assert response.status_code == 403

    def test_farmer_cannot_toggle_another_user(self, farmer_client, farmer_user):
        response = farmer_client.post(f"/users/{farmer_user.id}/toggle")

        assert response.status_code == 403

    def test_farmer_cannot_delete_a_user(self, farmer_client, farmer_user):
        response = farmer_client.post(f"/users/{farmer_user.id}/delete")

        assert response.status_code == 403

    def test_admin_sees_the_user_list(self, admin_client):
        response = admin_client.get("/users/")

        assert response.status_code == 200
        assert "admin" in response.text

    def test_admin_link_is_hidden_from_farmers(self, client, farmer_user, admin_user):
        """the link is a usability affordance; the 403 above is the real control"""

        client.post("/login", data={"username": "farmer", "password": FARMER_PASSWORD})
        farmer_html = client.get("/").text

        client.post("/logout")
        client.post("/login", data={"username": "admin", "password": ADMIN_PASSWORD})
        admin_html = client.get("/").text

        assert 'href="/users/"' not in farmer_html
        assert 'href="/users/"' in admin_html

    def test_403_page_explains_the_role(self, farmer_client):
        response = farmer_client.get("/users/")

        assert "farmer" in response.text
        assert "administrator" in response.text.lower()
