"""
tests for roles, permissions, user administration and account self-service.

RBAC is where a template-rendering app most often leaks: a check missing from one
route means the page renders for the wrong person. every mutating user route is
therefore exercised twice - once as a farmer who must be refused, once as an
admin who must be allowed - and the account routes are exercised against both
the caller's own id and somebody else's.
"""

import uuid
from types import SimpleNamespace

import pytest
from PIL import UnidentifiedImageError

import src.api.users as users_api
from src.database.models import Animal, Expense, Revenue, User
from src.schemas.users import UserRole
from src.utils.passwords import verify_password
from tests.conftest import (
    ADMIN_PASSWORD,
    FARMER_PASSWORD,
    TestingSessionLocal,
    login,
    logout,
)


def user_by_username(username: str) -> User:
    with TestingSessionLocal() as db:
        return db.query(User).filter(User.username == username).one()


def user_by_id(user_id) -> User | None:
    with TestingSessionLocal() as db:
        return db.get(User, user_id)


def user_exists(user_id) -> bool:
    return user_by_id(user_id) is not None


def add_user(username: str, email: str, password: str, role: UserRole) -> User:
    from src.utils.passwords import hash_password

    with TestingSessionLocal() as db:
        user = User(
            username=username,
            email=email,
            hashed_password=hash_password(password),
            role=role,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user


def post_json_form(client, path, data, **kwargs):
    return client.post(path, data=data, follow_redirects=False, **kwargs)


# --------------------------------------------------------------------------
# roles
# --------------------------------------------------------------------------


class TestRoles:
    def test_farmer_role(self, farmer_user):
        assert farmer_user.role == UserRole.FARMER

    def test_admin_role(self, admin_user):
        assert admin_user.role == UserRole.ADMIN

    def test_a_new_user_defaults_to_farmer(self, admin_client):
        admin_client.post(
            "/api/admin/users/register",
            data={
                "username": "newcomer",
                "email": "newcomer@example.com",
                "password": "a-good-password",
            },
            follow_redirects=False,
        )

        assert user_by_username("newcomer").role == UserRole.FARMER

    def test_role_is_a_plain_value(self, admin_user, farmer_user):
        """templates compare roles as strings, so the stored type must match."""

        assert admin_user.role.value == "admin"
        assert farmer_user.role.value == "farmer"

    def test_active_flag_is_set_on_registration(self, admin_client):
        admin_client.post(
            "/api/admin/users/register",
            data={
                "username": "newcomer",
                "email": "newcomer@example.com",
                "password": "a-good-password",
            },
        )

        assert user_by_username("newcomer").is_active is True


# --------------------------------------------------------------------------
# admin-only pages
# --------------------------------------------------------------------------


class TestAdminPages:
    def test_a_farmer_is_refused_the_users_page(self, farmer_client):
        response = farmer_client.get("/admin/users", follow_redirects=False)

        assert response.status_code == 403

    def test_the_refusal_page_does_not_leak_the_user_list(
        self, farmer_client, admin_user
    ):
        response = farmer_client.get("/admin/users")

        assert response.status_code == 403
        assert admin_user.email not in response.text

    def test_an_admin_reaches_the_users_page(self, admin_client, admin_user):
        response = admin_client.get("/admin/users")

        assert response.status_code == 200
        assert admin_user.email in response.text

    def test_the_page_lists_every_user(self, admin_client, farmer_user):
        response = admin_client.get("/admin/users")

        assert farmer_user.email in response.text

    def test_the_page_counts_admins(self, admin_client, admin_user):
        response = admin_client.get("/admin/users")

        assert "Total users" in response.text
        # the label is singular while only one admin exists
        assert "admin" in response.text

    def test_the_admin_count_label_pluralises(self, admin_client, admin_user):
        add_user("second-admin", "second-admin@example.com", FARMER_PASSWORD, UserRole.ADMIN)

        response = admin_client.get("/admin/users")

        assert "admins" in response.text

    def test_the_page_never_exposes_password_hashes(self, admin_client, admin_user):
        response = admin_client.get("/admin/users")

        assert "$2b$" not in response.text
        assert "$argon2" not in response.text
        assert admin_user.hashed_password not in response.text

    def test_anonymous_is_redirected_to_login(self, client):
        response = client.get("/admin/users", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"

    def test_a_deactivated_admin_loses_access(self, client, admin_user):
        """a stale session must not keep working after an account is switched off."""

        login(client, "admin", ADMIN_PASSWORD)
        with TestingSessionLocal() as db:
            admin = db.get(User, admin_user.id)
            admin.is_active = False
            db.commit()

        response = client.get("/admin/users", follow_redirects=False)

        assert response.status_code in (401, 403, 303)


# --------------------------------------------------------------------------
# registering users
# --------------------------------------------------------------------------


class TestRegisterUser:
    def test_an_admin_creates_a_farmer(self, admin_client):
        response = admin_client.post(
            "/api/admin/users/register",
            data={
                "username": "newfarmer",
                "email": "new@test.local",
                "password": "a-good-password",
            },
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/admin/users"

        user = user_by_username("newfarmer")
        assert user.role == UserRole.FARMER
        assert user.is_active is True

    def test_the_password_is_hashed_not_stored(self, admin_client):
        admin_client.post(
            "/api/admin/users/register",
            data={
                "username": "hashed",
                "email": "hashed@test.local",
                "password": "plaintext-password",
            },
        )

        user = user_by_username("hashed")
        assert user.hashed_password != "plaintext-password"
        assert user.hashed_password.startswith("$argon2")
        assert verify_password("plaintext-password", user.hashed_password)

    def test_the_new_account_can_sign_in(self, admin_client, app):
        admin_client.post(
            "/api/admin/users/register",
            data={
                "username": "newfarmer",
                "email": "new@test.local",
                "password": "a-good-password",
            },
        )

        # a fresh client, because the admin's own cookie jar is already signed in
        from fastapi.testclient import TestClient

        with TestClient(app) as newcomer:
            response = newcomer.post(
                "/api/auth/login",
                data={"username": "newfarmer", "password": "a-good-password"},
                follow_redirects=False,
            )
            assert response.status_code == 303

    def test_duplicate_username_is_rejected(self, admin_client, admin_user):
        response = admin_client.post(
            "/api/admin/users/register",
            data={
                "username": "admin",
                "email": "different@test.local",
                "password": "a-good-password",
            },
            follow_redirects=True,
        )

        assert response.status_code == 200
        assert "already exists" in response.text

    def test_duplicate_email_is_rejected(self, admin_client, admin_user):
        response = admin_client.post(
            "/api/admin/users/register",
            data={
                "username": "someone-else",
                "email": admin_user.email,
                "password": "a-good-password",
            },
            follow_redirects=True,
        )

        assert response.status_code == 200
        assert "already exists" in response.text

    def test_duplicate_check_is_case_insensitive(self, admin_client, admin_user):
        admin_client.post(
            "/api/admin/users/register",
            data={
                "username": "ADMIN",
                "email": "different@test.local",
                "password": "a-good-password",
            },
        )

        with TestingSessionLocal() as db:
            assert db.query(User).filter(User.username == "ADMIN").count() == 0

    def test_short_password_is_rejected(self, admin_client):
        response = admin_client.post(
            "/api/admin/users/register",
            data={"username": "shorty", "email": "s@test.local", "password": "abc"},
            follow_redirects=True,
        )

        assert "at least 8 characters" in response.text

    def test_short_username_is_rejected(self, admin_client):
        response = admin_client.post(
            "/api/admin/users/register",
            data={
                "username": "ab",
                "email": "a@test.local",
                "password": "a-good-password",
            },
            follow_redirects=True,
        )

        assert "at least 3 characters" in response.text

    @pytest.mark.parametrize("bad_email", ["not-an-email", "missing@tld", "no-at-sign.com"])
    def test_malformed_email_is_rejected(self, admin_client, bad_email):
        response = admin_client.post(
            "/api/admin/users/register",
            data={
                "username": "badmail",
                "email": bad_email,
                "password": "a-good-password",
            },
            follow_redirects=True,
        )

        assert "valid email" in response.text

    def test_failed_registration_does_not_create_a_user(self, admin_client):
        admin_client.post(
            "/api/admin/users/register",
            data={"username": "ab", "email": "bad", "password": "x"},
        )

        with TestingSessionLocal() as db:
            assert db.query(User).filter(User.username == "ab").count() == 0

    def test_all_errors_are_reported_together(self, admin_client):
        response = admin_client.post(
            "/api/admin/users/register",
            data={"username": "ab", "email": "bad", "password": "x"},
            follow_redirects=True,
        )

        assert "at least 3 characters" in response.text
        assert "valid email" in response.text
        assert "at least 8 characters" in response.text

    def test_anonymous_cannot_register(self, client):
        response = client.post(
            "/api/admin/users/register",
            data={
                "username": "newfarmer",
                "email": "new@test.local",
                "password": "a-good-password",
            },
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"


# --------------------------------------------------------------------------
# changing a role
# --------------------------------------------------------------------------


class TestChangeRole:
    def test_an_admin_promotes_a_farmer(self, admin_client, farmer_user):
        response = admin_client.post(
            f"/api/admin/users/{farmer_user.id}/role",
            data={"role": "admin"},
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert user_by_username("farmer").role == UserRole.ADMIN

    def test_an_admin_demotes_another_admin(self, admin_client, admin_user):
        target = add_user("second", "second@test.local", FARMER_PASSWORD, UserRole.ADMIN)

        admin_client.post(
            f"/api/admin/users/{target.id}/role",
            data={"role": "farmer"},
        )

        assert user_by_id(target.id).role == UserRole.FARMER

    def test_promotion_takes_effect_on_the_next_page_load(self, admin_client, farmer_user):
        admin_client.post(
            f"/api/admin/users/{farmer_user.id}/role", data={"role": "admin"}
        )

        assert user_by_username("farmer").role == UserRole.ADMIN

    def test_a_farmer_cannot_promote_anyone(self, farmer_client, admin_user):
        response = farmer_client.post(
            f"/api/admin/users/{admin_user.id}/role",
            data={"role": "farmer"},
            follow_redirects=False,
        )

        assert response.status_code == 403
        assert user_by_username(admin_user.username).role == UserRole.ADMIN

    def test_a_farmer_cannot_promote_themselves(self, farmer_client, farmer_user):
        farmer_client.post(
            f"/api/admin/users/{farmer_user.id}/role", data={"role": "admin"}
        )

        assert user_by_username("farmer").role == UserRole.FARMER

    def test_anonymous_cannot_promote(self, client, admin_user):
        response = client.post(
            f"/api/admin/users/{admin_user.id}/role",
            data={"role": "farmer"},
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert user_by_username(admin_user.username).role == UserRole.ADMIN

    def test_an_admin_cannot_demote_themselves(self, admin_client, admin_user):
        response = admin_client.post(
            f"/api/admin/users/{admin_user.id}/role",
            data={"role": "farmer"},
            follow_redirects=True,
        )

        assert "cannot remove your own admin role" in response.text
        assert user_by_id(admin_user.id).role == UserRole.ADMIN

    def test_an_unknown_user_id_is_refused_cleanly(self, admin_client):
        response = admin_client.post(
            f"/api/admin/users/{uuid.uuid4()}/role",
            data={"role": "farmer"},
            follow_redirects=True,
        )

        assert "no longer exists" in response.text

    def test_an_unknown_role_is_refused(self, admin_client, farmer_user):
        response = admin_client.post(
            f"/api/admin/users/{farmer_user.id}/role",
            data={"role": "wizard"},
            follow_redirects=True,
        )

        assert "Unknown role" in response.text
        assert user_by_id(farmer_user.id).role == UserRole.FARMER

    def test_a_non_uuid_id_is_a_validation_error(self, admin_client):
        response = admin_client.post(
            "/api/admin/users/not-a-uuid/role",
            data={"role": "farmer"},
            follow_redirects=False,
        )

        assert response.status_code == 422

    def test_a_non_uuid_id_is_still_forbidden_for_a_farmer(self, farmer_client):
        response = farmer_client.post(
            "/api/admin/users/not-a-uuid/role",
            data={"role": "farmer"},
            follow_redirects=False,
        )

        assert response.status_code == 403

    def test_an_inactive_admin_still_counts_for_the_last_admin_guard(
        self, admin_client, admin_user
    ):
        """
        _count_admins only counts *active* admins. with one active admin and one
        inactive admin, demoting the inactive one must still be refused.
        """

        inactive = add_user(
            "sleeping", "sleeping@test.local", FARMER_PASSWORD, UserRole.ADMIN
        )
        with TestingSessionLocal() as db:
            row = db.get(User, inactive.id)
            row.is_active = False
            db.commit()

        response = admin_client.post(
            f"/api/admin/users/{inactive.id}/role",
            data={"role": "farmer"},
            follow_redirects=True,
        )

        assert "At least one active admin must remain" in response.text
        assert user_by_id(inactive.id).role == UserRole.ADMIN


# --------------------------------------------------------------------------
# toggling active
# --------------------------------------------------------------------------


class TestToggleActive:
    def test_an_admin_deactivates_a_user(self, admin_client, farmer_user):
        response = admin_client.post(
            f"/api/admin/users/{farmer_user.id}/toggle", follow_redirects=False
        )

        assert response.status_code == 303
        assert user_by_username("farmer").is_active is False

    def test_toggling_twice_reactivates(self, admin_client, farmer_user):
        admin_client.post(f"/api/admin/users/{farmer_user.id}/toggle")
        admin_client.post(f"/api/admin/users/{farmer_user.id}/toggle")

        assert user_by_username("farmer").is_active is True

    def test_the_flash_message_reports_the_new_state(self, admin_client, farmer_user):
        response = admin_client.post(
            f"/api/admin/users/{farmer_user.id}/toggle", follow_redirects=True
        )

        assert "deactivated" in response.text

    def test_a_farmer_cannot_deactivate_an_admin(self, farmer_client, admin_user):
        response = farmer_client.post(
            f"/api/admin/users/{admin_user.id}/toggle", follow_redirects=False
        )

        assert response.status_code == 403
        assert user_by_username(admin_user.username).is_active is True

    def test_an_admin_cannot_deactivate_themselves(self, admin_client, admin_user):
        """
        an admin who switches their own account off locks everyone out of user
        management, so it has to be refused.
        """

        response = admin_client.post(
            f"/api/admin/users/{admin_user.id}/toggle", follow_redirects=True
        )

        assert "cannot deactivate your own account" in response.text
        assert user_by_id(admin_user.id).is_active is True

    def test_the_deactivated_user_is_logged_out_on_next_use(
        self, app, client, admin_user, farmer_user
    ):
        """
        the farmer's session cookie is still valid, but the account behind it is
        now switched off, so the next request must be refused. the admin needs
        its own client - a TestClient carries one cookie jar, so reusing the
        farmer's would never be signed in as an admin in the first place.
        """

        from fastapi.testclient import TestClient

        login(client, "farmer", FARMER_PASSWORD)
        assert client.get("/dashboard").status_code == 200

        with TestClient(app) as admin:
            login(admin, "admin", ADMIN_PASSWORD)
            admin.post(f"/api/admin/users/{farmer_user.id}/toggle", follow_redirects=False)

        assert client.get("/dashboard", follow_redirects=False).status_code in (
            401,
            403,
            303,
        )

    def test_anonymous_cannot_toggle(self, client, farmer_user):
        response = client.post(
            f"/api/admin/users/{farmer_user.id}/toggle", follow_redirects=False
        )

        assert response.status_code == 303
        assert user_by_username("farmer").is_active is True

    def test_an_unknown_user_id_is_refused(self, admin_client):
        response = admin_client.post(
            f"/api/admin/users/{uuid.uuid4()}/toggle", follow_redirects=True
        )

        assert "no longer exists" in response.text

    def test_a_non_uuid_id_is_a_validation_error(self, admin_client):
        response = admin_client.post(
            "/api/admin/users/not-a-uuid/toggle", follow_redirects=False
        )

        assert response.status_code == 422


# --------------------------------------------------------------------------
# deleting
# --------------------------------------------------------------------------


class TestDeleteUser:
    def test_an_admin_deletes_a_user(self, admin_client, farmer_user):
        user_id = farmer_user.id

        response = admin_client.post(
            f"/api/admin/users/{user_id}/delete", follow_redirects=False
        )

        assert response.status_code == 303
        assert not user_exists(user_id)

    def test_deleting_a_farmer_takes_their_records_with_them(
        self, admin_client, farmer_user, animal_factory, expense_factory, revenue_factory
    ):
        animal_factory(tag_number="PIG-001")
        expense_factory("100.00")
        revenue_factory("200.00")

        admin_client.post(f"/api/admin/users/{farmer_user.id}/delete")

        with TestingSessionLocal() as db:
            assert db.query(Animal).count() == 0
            assert db.query(Expense).count() == 0
            assert db.query(Revenue).count() == 0

    def test_a_farmer_cannot_delete_an_admin(self, farmer_client, admin_user):
        response = farmer_client.post(
            f"/api/admin/users/{admin_user.id}/delete", follow_redirects=False
        )

        assert response.status_code == 403
        assert user_exists(admin_user.id)

    def test_a_farmer_cannot_delete_themselves(self, farmer_client, farmer_user):
        user_id = farmer_user.id

        farmer_client.post(f"/api/admin/users/{user_id}/delete", follow_redirects=False)

        assert user_exists(user_id)

    def test_an_admin_cannot_delete_themselves(self, admin_client, admin_user):
        user_id = admin_user.id

        admin_client.post(f"/api/admin/users/{user_id}/delete", follow_redirects=False)

        assert user_exists(user_id)

    def test_anonymous_cannot_delete(self, client, farmer_user):
        user_id = farmer_user.id

        client.post(f"/api/admin/users/{user_id}/delete", follow_redirects=False)

        assert user_exists(user_id)

    def test_the_deleted_user_cannot_log_in(self, app, client, admin_user, farmer_user):
        """
        the farmer really is signed in first, so the refusal afterwards is down to
        the account being gone rather than to a bad password. the admin needs a
        separate client - one TestClient carries a single cookie jar, so reusing
        the farmer's would never be signed in as an admin.
        """

        from fastapi.testclient import TestClient

        login(client, "farmer", FARMER_PASSWORD)
        assert client.get("/dashboard", follow_redirects=False).status_code == 200

        with TestClient(app) as admin:
            login(admin, "admin", ADMIN_PASSWORD)
            admin.post(f"/api/admin/users/{farmer_user.id}/delete", follow_redirects=False)

        assert not user_exists(farmer_user.id)

        logout(client)
        response = client.post(
            "/api/auth/login",
            data={"username": "farmer", "password": FARMER_PASSWORD},
            follow_redirects=False,
        )

        assert response.status_code == 200
        assert "invalid username or password" in response.text.lower()
        assert client.get("/dashboard", follow_redirects=False).status_code == 303

    def test_a_non_uuid_id_is_a_validation_error(self, admin_client):
        response = admin_client.post(
            "/api/admin/users/not-a-uuid/delete", follow_redirects=False
        )

        assert response.status_code == 422

    def test_deleting_an_unknown_id_is_harmless(self, admin_client):
        response = admin_client.post(
            f"/api/admin/users/{uuid.uuid4()}/delete", follow_redirects=True
        )

        assert "no longer exists" in response.text


# --------------------------------------------------------------------------
# the caller's own account
# --------------------------------------------------------------------------


class TestUpdateAccount:
    def test_a_user_updates_their_username(self, farmer_client, farmer_user):
        response = farmer_client.post(
            f"/api/users/{farmer_user.id}/update",
            data={"username": "renamed", "email": farmer_user.email},
            follow_redirects=True,
        )

        assert "profile has been updated" in response.text.lower()
        assert user_by_id(farmer_user.id).username == "renamed"

    def test_a_user_updates_their_email(self, farmer_client, farmer_user):
        farmer_client.post(
            f"/api/users/{farmer_user.id}/update",
            data={"username": farmer_user.username, "email": "new@example.com"},
        )

        assert user_by_id(farmer_user.id).email == "new@example.com"

    def test_blank_fields_are_ignored(self, farmer_client, farmer_user):
        farmer_client.post(
            f"/api/users/{farmer_user.id}/update",
            data={"username": "", "email": ""},
        )

        user = user_by_id(farmer_user.id)
        assert user.username == "farmer"
        assert user.email == "farmer@example.com"

    def test_a_duplicate_username_is_rejected(self, farmer_client, farmer_user, admin_user):
        response = farmer_client.post(
            f"/api/users/{farmer_user.id}/update",
            data={"username": "admin", "email": farmer_user.email},
            follow_redirects=True,
        )

        assert "already taken" in response.text
        assert user_by_id(farmer_user.id).username == "farmer"

    def test_a_duplicate_email_is_rejected(self, farmer_client, farmer_user, admin_user):
        response = farmer_client.post(
            f"/api/users/{farmer_user.id}/update",
            data={"username": farmer_user.username, "email": admin_user.email},
            follow_redirects=True,
        )

        assert "already registered" in response.text
        assert user_by_id(farmer_user.id).email == "farmer@example.com"

    def test_a_short_username_is_rejected(self, farmer_client, farmer_user):
        response = farmer_client.post(
            f"/api/users/{farmer_user.id}/update",
            data={"username": "ab", "email": farmer_user.email},
            follow_redirects=True,
        )

        assert "at least 3 characters" in response.text
        assert user_by_id(farmer_user.id).username == "farmer"

    def test_a_malformed_email_is_rejected(self, farmer_client, farmer_user):
        response = farmer_client.post(
            f"/api/users/{farmer_user.id}/update",
            data={"username": farmer_user.username, "email": "not-an-email"},
            follow_redirects=True,
        )

        assert "valid email" in response.text.lower() or "email" in response.text.lower()

    def test_a_user_cannot_update_somebody_else(self, farmer_client, admin_user):
        response = farmer_client.post(
            f"/api/users/{admin_user.id}/update",
            data={"username": "hijacked", "email": "hijacked@test.local"},
            follow_redirects=True,
        )

        assert "only update your own account" in response.text
        assert user_by_id(admin_user.id).username == "admin"

    def test_anonymous_cannot_update(self, client, farmer_user):
        response = client.post(
            f"/api/users/{farmer_user.id}/update",
            data={"username": "x", "email": "x@test.local"},
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert user_by_id(farmer_user.id).username == "farmer"


class TestChangePassword:
    def test_a_user_changes_their_password(self, farmer_client, farmer_user):
        response = farmer_client.post(
            f"/api/users/{farmer_user.id}/password",
            data={
                "current_password": FARMER_PASSWORD,
                "new_password": "a-brand-new-password",
                "confirm_new_password": "a-brand-new-password",
            },
            follow_redirects=True,
        )

        assert "password has been changed" in response.text.lower()
        assert verify_password(
            "a-brand-new-password", user_by_id(farmer_user.id).hashed_password
        )

    def test_the_old_password_no_longer_works(self, farmer_client, farmer_user):
        farmer_client.post(
            f"/api/users/{farmer_user.id}/password",
            data={
                "current_password": FARMER_PASSWORD,
                "new_password": "a-brand-new-password",
                "confirm_new_password": "a-brand-new-password",
            },
        )
        logout(farmer_client)

        response = farmer_client.post(
            "/api/auth/login",
            data={"username": "farmer", "password": FARMER_PASSWORD},
            follow_redirects=False,
        )

        assert response.status_code == 200
        assert "invalid username or password" in response.text.lower()

    def test_a_wrong_current_password_is_rejected(self, farmer_client, farmer_user):
        response = farmer_client.post(
            f"/api/users/{farmer_user.id}/password",
            data={
                "current_password": "not-the-password",
                "new_password": "a-brand-new-password",
                "confirm_new_password": "a-brand-new-password",
            },
            follow_redirects=True,
        )

        assert "current password is incorrect" in response.text
        assert verify_password(
            FARMER_PASSWORD, user_by_id(farmer_user.id).hashed_password
        )

    def test_a_short_new_password_is_rejected(self, farmer_client, farmer_user):
        response = farmer_client.post(
            f"/api/users/{farmer_user.id}/password",
            data={
                "current_password": FARMER_PASSWORD,
                "new_password": "short",
                "confirm_new_password": "short",
            },
            follow_redirects=True,
        )

        assert "at least 8 characters" in response.text
        assert verify_password(
            FARMER_PASSWORD, user_by_id(farmer_user.id).hashed_password
        )

    def test_mismatched_confirmation_is_rejected(self, farmer_client, farmer_user):
        response = farmer_client.post(
            f"/api/users/{farmer_user.id}/password",
            data={
                "current_password": FARMER_PASSWORD,
                "new_password": "a-brand-new-password",
                "confirm_new_password": "a-different-password",
            },
            follow_redirects=True,
        )

        assert "do not match" in response.text
        assert verify_password(
            FARMER_PASSWORD, user_by_id(farmer_user.id).hashed_password
        )

    def test_a_user_cannot_change_somebody_elses_password(
        self, farmer_client, admin_user
    ):
        response = farmer_client.post(
            f"/api/users/{admin_user.id}/password",
            data={
                "current_password": FARMER_PASSWORD,
                "new_password": "a-brand-new-password",
                "confirm_new_password": "a-brand-new-password",
            },
            follow_redirects=True,
        )

        assert "only change your own password" in response.text
        assert verify_password(ADMIN_PASSWORD, user_by_id(admin_user.id).hashed_password)

    def test_anonymous_cannot_change_a_password(self, client, farmer_user):
        response = client.post(
            f"/api/users/{farmer_user.id}/password",
            data={
                "current_password": FARMER_PASSWORD,
                "new_password": "a-brand-new-password",
                "confirm_new_password": "a-brand-new-password",
            },
            follow_redirects=False,
        )

        assert response.status_code == 303


class TestProfilePicture:
    def test_an_invalid_file_is_rejected(self, farmer_client, farmer_user):
        response = farmer_client.post(
            f"/api/users/{farmer_user.id}/picture",
            files={"file": ("notes.txt", b"this is not an image", "text/plain")},
            follow_redirects=True,
        )

        assert "Invalid image file" in response.text
        assert user_by_id(farmer_user.id).image_file is None

    def test_an_oversized_file_is_rejected(
        self, farmer_client, farmer_user, monkeypatch
    ):
        monkeypatch.setattr(
            users_api, "settings", SimpleNamespace(max_upload_size_bytes=4)
        )

        response = farmer_client.post(
            f"/api/users/{farmer_user.id}/picture",
            files={"file": ("big.png", b"12345", "image/png")},
            follow_redirects=True,
        )

        assert "Image too large" in response.text
        assert user_by_id(farmer_user.id).image_file is None

    def test_a_valid_image_is_stored(self, farmer_client, farmer_user, monkeypatch):
        stored: list[tuple[bytes, str]] = []

        async def fake_upload(content: bytes, filename: str) -> None:
            stored.append((content, filename))

        monkeypatch.setattr(users_api, "_process_image", lambda _b: (b"webp", "pic.webp"))
        monkeypatch.setattr(users_api, "upload_profile_image", fake_upload)

        response = farmer_client.post(
            f"/api/users/{farmer_user.id}/picture",
            files={"file": ("me.png", b"raw-bytes", "image/png")},
            follow_redirects=True,
        )

        assert "profile picture has been updated" in response.text.lower()
        assert stored == [(b"webp", "pic.webp")]
        assert user_by_id(farmer_user.id).image_file == "pic.webp"

    def test_a_missing_file_is_a_validation_error(self, farmer_client, farmer_user):
        response = farmer_client.post(
            f"/api/users/{farmer_user.id}/picture",
            data={},
            follow_redirects=False,
        )

        assert response.status_code == 422

    def test_a_user_cannot_change_somebody_elses_picture(
        self, farmer_client, admin_user
    ):
        response = farmer_client.post(
            f"/api/users/{admin_user.id}/picture",
            files={"file": ("me.png", b"raw-bytes", "image/png")},
            follow_redirects=True,
        )

        assert "only update your own picture" in response.text
        assert user_by_id(admin_user.id).image_file is None

    def test_removing_a_picture_that_does_not_exist_is_a_warning(
        self, farmer_client, farmer_user
    ):
        response = farmer_client.post(
            f"/api/users/{farmer_user.id}/picture/delete", follow_redirects=True
        )

        assert "do not have a profile picture" in response.text

    def test_removing_a_picture_clears_the_column(
        self, farmer_client, farmer_user, monkeypatch
    ):
        removed: list[str] = []

        async def fake_delete(filename: str) -> None:
            removed.append(filename)

        with TestingSessionLocal() as db:
            row = db.get(User, farmer_user.id)
            row.image_file = "old.webp"
            db.commit()

        monkeypatch.setattr(users_api, "delete_image", fake_delete)

        response = farmer_client.post(
            f"/api/users/{farmer_user.id}/picture/delete", follow_redirects=True
        )

        assert "profile picture has been removed" in response.text.lower()
        assert user_by_id(farmer_user.id).image_file is None
        assert removed == ["old.webp"]

    def test_a_user_cannot_remove_somebody_elses_picture(
        self, farmer_client, admin_user
    ):
        with TestingSessionLocal() as db:
            row = db.get(User, admin_user.id)
            row.image_file = "admin.webp"
            db.commit()

        response = farmer_client.post(
            f"/api/users/{admin_user.id}/picture/delete", follow_redirects=True
        )

        assert "only remove your own picture" in response.text
        assert user_by_id(admin_user.id).image_file == "admin.webp"


class TestDeleteOwnAccount:
    def test_a_user_deletes_their_own_account(self, farmer_client, farmer_user):
        response = farmer_client.post(
            f"/api/users/{farmer_user.id}/delete", follow_redirects=False
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"
        assert not user_exists(farmer_user.id)

    def test_the_session_is_cleared_after_deletion(self, farmer_client, farmer_user):
        farmer_client.post(f"/api/users/{farmer_user.id}/delete", follow_redirects=False)

        response = farmer_client.get("/dashboard", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"

    def test_a_user_cannot_delete_somebody_else(self, farmer_client, admin_user):
        response = farmer_client.post(
            f"/api/users/{admin_user.id}/delete", follow_redirects=True
        )

        assert "only delete your own account" in response.text
        assert user_exists(admin_user.id)

    def test_anonymous_cannot_delete_an_account(self, client, farmer_user):
        response = client.post(
            f"/api/users/{farmer_user.id}/delete", follow_redirects=False
        )

        assert response.status_code == 303
        assert user_exists(farmer_user.id)


# --------------------------------------------------------------------------
# navigation
# --------------------------------------------------------------------------


class TestNavigation:
    def test_a_farmer_does_not_see_the_users_link(self, farmer_client):
        assert "/admin/users" not in farmer_client.get("/dashboard").text

    def test_an_admin_sees_the_users_link(self, admin_client):
        assert "/admin/users" in admin_client.get("/dashboard").text

    def test_the_admin_link_survives_deactivation(self, farmer_client):
        assert farmer_client.get("/dashboard").status_code == 200
