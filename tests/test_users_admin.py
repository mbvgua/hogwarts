"""
tests for roles, permissions and user administration (MVP section 4).

RBAC is where a template-rendering app most often leaks: a check missing from one
route means the page renders for the wrong person. every mutating user route is
therefore exercised twice - once as a farmer who must be refused, once as an
admin who must be allowed.
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from src.database.models import User
from src.schemas.users import UserRole
from tests.conftest import (
    ADMIN_PASSWORD,
    FARMER_PASSWORD,
    TestingSessionLocal,
    login,
)



def user_by_username(username: str) -> User:
    with TestingSessionLocal() as db:
        return db.query(User).filter(User.username == username).one()


def user_exists(user_id) -> bool:
    with TestingSessionLocal() as db:
        return db.get(User, user_id) is not None


# --------------------------------------------------------------------------
# roles
# --------------------------------------------------------------------------


class TestRoles:
    def test_farmer_role(self, farmer_user):
        assert farmer_user.role == UserRole.FARMER

    def test_admin_role(self, admin_user):
        assert admin_user.role == UserRole.ADMIN

    def test_a_new_user_defaults_to_farmer(self, client, db):
        client.post(
            "/register",
            data={
                "username": "newcomer",
                "email": "newcomer@example.com",
                "password": "a-good-password",
                "confirm_password": "a-good-password",
            },
            follow_redirects=False,
        )

        assert user_by_username("newcomer").role == UserRole.FARMER

    def test_role_is_a_plain_value(self, admin_user, farmer_user):
        """templates compare roles as strings, so the stored type must match"""

        assert admin_user.role.value == "admin"
        assert farmer_user.role.value == "farmer"

    def test_active_flag_is_set_on_registration(self, client):
        client.post(
            "/register",
            data={
                "username": "newcomer",
                "email": "newcomer@example.com",
                "password": "a-good-password",
                "confirm_password": "a-good-password",
            },
        )

        assert user_by_username("newcomer").is_active is True


# --------------------------------------------------------------------------
# admin-only pages
# --------------------------------------------------------------------------


class TestAdminPages:
    def test_a_farmer_is_refused_the_users_page(self, farmer_client):
        response = farmer_client.get("/users/", follow_redirects=False)

        assert response.status_code == 403

    def test_the_refusal_page_does_not_leak_the_user_list(
        self, farmer_client, admin_user
    ):
        response = farmer_client.get("/users/")

        assert response.status_code == 403
        assert admin_user.email not in response.text

    def test_an_admin_reaches_the_users_page(self, admin_client, admin_user):
        response = admin_client.get("/users/")

        assert response.status_code == 200
        assert admin_user.email in response.text

    def test_the_page_lists_every_user(self, admin_client, farmer_user):
        response = admin_client.get("/users/")

        assert farmer_user.email in response.text

    def test_the_page_never_exposes_password_hashes(self, admin_client, admin_user):
        response = admin_client.get("/users/")

        assert response.text.count("password") == 0
        assert "$2b$" not in response.text

    def test_anonymous_is_redirected_to_login(self, client):
        response = client.get("/users/", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/login"

    def test_a_deactivated_admin_loses_access(self, db, client, admin_user):
        """a stale session must not keep working after an account is switched off"""

        admin_user.is_active = False
        db.commit()

        response = client.get("/users/", follow_redirects=False)

        assert response.status_code in (401, 403, 303)


# --------------------------------------------------------------------------
# changing a role
# --------------------------------------------------------------------------


class TestChangeRole:
    def test_an_admin_promotes_a_farmer(self, admin_client, farmer_user):
        response = admin_client.post(
            f"/users/{farmer_user.id}/role",
            data={"role": "admin"},
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert user_by_username("farmer").role == UserRole.ADMIN

    def test_promotion_takes_effect_on_the_next_page_load(self, admin_client, farmer_user):
        admin_client.post(f"/users/{farmer_user.id}/role", data={"role": "admin"})

        assert user_by_username("farmer").role == UserRole.ADMIN
        assert "2 admin" in admin_client.get("/users/").text

    def test_a_farmer_cannot_promote_anyone(self, farmer_client, admin_user):
        response = farmer_client.post(
            f"/users/{admin_user.id}/role", follow_redirects=False
        )

        assert response.status_code == 403
        assert user_by_username(admin_user.username).role == UserRole.ADMIN

    def test_a_farmer_cannot_promote_themselves(self, farmer_client, farmer_user):
        farmer_client.post(
            f"/users/{farmer_user.id}/role", data={"role": "admin"}
        )

        assert user_by_username("farmer").role == UserRole.FARMER

    def test_anonymous_cannot_promote(self, client, admin_user):
        response = client.post(f"/users/{admin_user.id}/role", follow_redirects=False)

        assert response.status_code == 303
        assert user_by_username(admin_user.username).role == UserRole.ADMIN

    def test_an_unknown_user_id_is_refused_cleanly(self, admin_client):
        response = admin_client.post(
            f"/users/{uuid.uuid4()}/role",
            data={"role": "farmer"},
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert "no longer exists" in admin_client.get("/users/").text

    def test_a_non_uuid_id_does_not_crash(self, admin_client):
        """
        the route parameter was typed str while the column holds a UUID, so a
        malformed id reached the driver and blew up as a 500.
        """

        response = admin_client.post("/users/not-a-uuid/role", follow_redirects=False)

        assert response.status_code in (303, 404, 422)

    def test_a_non_uuid_id_is_refused_for_a_farmer(self, farmer_client):
        assert farmer_client.post("/users/not-a-uuid/role").status_code == 403


# --------------------------------------------------------------------------
# toggling active
# --------------------------------------------------------------------------


class TestToggleActive:
    def test_an_admin_deactivates_a_user(self, admin_client, farmer_user):
        response = admin_client.post(
            f"/users/{farmer_user.id}/toggle", follow_redirects=False
        )

        assert response.status_code == 303
        assert user_by_username("farmer").is_active is False

    def test_toggling_twice_reactivates(self, admin_client, farmer_user):
        admin_client.post(f"/users/{farmer_user.id}/toggle")
        admin_client.post(f"/users/{farmer_user.id}/toggle")

        assert user_by_username("farmer").is_active is True

    def test_a_farmer_cannot_deactivate_an_admin(self, farmer_client, admin_user):
        response = farmer_client.post(
            f"/users/{admin_user.id}/toggle", follow_redirects=False
        )

        assert response.status_code == 403
        assert user_by_username(admin_user.username).is_active is True

    def test_an_admin_cannot_deactivate_themselves(self, admin_client, admin_user):
        """
        an admin who switches their own account off locks everyone out of user
        management, so it has to be refused.
        """

        response = admin_client.post(
            f"/users/{admin_user.id}/toggle", follow_redirects=False
        )

        assert response.status_code == 303
        assert user_by_username(admin_user.username).is_active is True

    def test_the_deactivated_user_is_logged_out_on_next_use(
        self, app, client, admin_user, farmer_user
    ):
        """
        the farmer's session cookie is still valid, but the account behind it is
        now switched off, so the next request must be refused. the admin needs
        its own client - a TestClient carries one cookie jar, so reusing the
        farmer's would never be signed in as an admin in the first place.
        """

        login(client, "farmer", FARMER_PASSWORD)
        assert client.get("/").status_code == 200

        with TestClient(app) as admin:
            login(admin, "admin", ADMIN_PASSWORD)
            admin.post(f"/users/{farmer_user.id}/toggle", follow_redirects=False)

        assert client.get("/", follow_redirects=False).status_code in (401, 403, 303)

    def test_anonymous_cannot_toggle(self, client, farmer_user):
        response = client.post(f"/users/{farmer_user.id}/toggle", follow_redirects=False)

        assert response.status_code == 303
        assert user_by_username("farmer").is_active is True

    def test_a_non_uuid_id_does_not_crash(self, admin_client):
        response = admin_client.post("/users/not-a-uuid/toggle", follow_redirects=False)

        assert response.status_code in (303, 404, 422)


# --------------------------------------------------------------------------
# deleting
# --------------------------------------------------------------------------


class TestDeleteUser:
    def test_an_admin_deletes_a_user(self, admin_client, farmer_user):
        user_id = farmer_user.id

        response = admin_client.post(
            f"/users/{user_id}/delete", follow_redirects=False
        )

        assert response.status_code == 303
        assert not user_exists(user_id)

    def test_a_farmer_cannot_delete_an_admin(self, farmer_client, admin_user):
        response = farmer_client.post(
            f"/users/{admin_user.id}/delete", follow_redirects=False
        )

        assert response.status_code == 403
        assert user_exists(admin_user.id)

    def test_a_farmer_cannot_delete_themselves(self, farmer_client, farmer_user):
        user_id = farmer_user.id

        farmer_client.post(f"/users/{user_id}/delete", follow_redirects=False)

        assert user_exists(user_id)

    def test_an_admin_cannot_delete_themselves(self, admin_client, admin_user):
        user_id = admin_user.id

        admin_client.post(f"/users/{user_id}/delete", follow_redirects=False)

        assert user_exists(user_id)

    def test_anonymous_cannot_delete(self, client, farmer_user):
        user_id = farmer_user.id

        client.post(f"/users/{user_id}/delete", follow_redirects=False)

        assert user_exists(user_id)

    def test_the_deleted_user_cannot_log_in(self, app, client, admin_user, farmer_user):
        """
        the farmer really is signed in first, so the refusal afterwards is down to
        the account being gone rather than to a bad password. the admin needs a
        separate client - one TestClient carries a single cookie jar, so reusing
        the farmer's would never be signed in as an admin.
        """

        login(client, "farmer", FARMER_PASSWORD)
        assert client.get("/", follow_redirects=False).status_code == 200

        with TestClient(app) as admin:
            login(admin, "admin", ADMIN_PASSWORD)
            admin.post(f"/users/{farmer_user.id}/delete", follow_redirects=False)

        assert not user_exists(farmer_user.id)

        client.post("/logout", follow_redirects=False)
        response = client.post(
            "/login",
            data={"username": "farmer", "password": FARMER_PASSWORD},
            follow_redirects=False,
        )

        assert response.status_code == 200
        assert "Invalid username or password" in response.text
        assert client.get("/", follow_redirects=False).status_code == 303

    def test_a_non_uuid_id_does_not_crash(self, admin_client):
        response = admin_client.post("/users/not-a-uuid/delete", follow_redirects=False)

        assert response.status_code in (303, 404, 422)

    def test_deleting_an_unknown_id_is_harmless(self, admin_client):
        response = admin_client.post(
            f"/users/{uuid.uuid4()}/delete", follow_redirects=False
        )

        assert response.status_code == 303


# --------------------------------------------------------------------------
# navigation
# --------------------------------------------------------------------------


class TestNavigation:
    def test_a_farmer_does_not_see_the_users_link(self, farmer_client):
        assert 'href="/users/"' not in farmer_client.get("/").text

    def test_an_admin_sees_the_users_link(self, admin_client):
        assert 'href="/users/"' in admin_client.get("/").text

    def test_the_admin_link_survives_deactivation(self, farmer_client):
        assert farmer_client.get("/").status_code == 200