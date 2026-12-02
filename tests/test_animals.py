"""
tests for herd management and weight/growth tracking.

covers identification and tagging, animal profiles, weight and growth logs, pen
assignment, ownership isolation and the money linked to an animal. the animal
endpoints live under ``/api/animals`` while the pages are read at ``/animals/``.
"""

from datetime import date, timedelta

import pytest

import src.api.animals as animals_api
from src.database.models import Animal, AnimalImage, WeightLog
from src.schemas.animals import AnimalSex, AnimalStatus
from src.services import animal_service
from tests.conftest import TestingSessionLocal, async_call

TODAY = date.today()


def count_animals() -> int:
    with TestingSessionLocal() as db:
        return db.query(Animal).count()


def animal_by_tag(tag: str) -> Animal:
    with TestingSessionLocal() as db:
        return db.query(Animal).filter(Animal.tag_number == tag).one()


def animal_by_id(animal_id: int) -> Animal | None:
    with TestingSessionLocal() as db:
        return db.get(Animal, animal_id)


def add_animal(client, **overrides):
    data = {
        "tag_number": "PIG-001",
        "name": "Bacon",
        "breed": "Large White",
        "sex": "female",
        "birth_date": "",
        "acquisition_date": "",
        "source": "",
        "pen": "Pen A",
        "status": "active",
    }
    data.update(overrides)

    return client.post("/api/animals/add", data=data, follow_redirects=False)


def log_weight(client, animal_id: int, follow_redirects=False, **overrides):
    data = {"weight_kg": "50.0", "recorded_on": "", "notes": ""}
    data.update(overrides)

    return client.post(
        f"/api/animals/{animal_id}/weights",
        data=data,
        follow_redirects=follow_redirects,
    )


# --------------------------------------------------------------------------
# listing
# --------------------------------------------------------------------------


class TestListAnimals:
    def test_requires_authentication(self, client):
        response = client.get("/animals/", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"

    def test_renders_an_empty_herd(self, farmer_client):
        response = farmer_client.get("/animals/")

        assert response.status_code == 200
        assert "No animals match" in response.text

    def test_lists_registered_animals(self, farmer_client, animal_factory):
        animal_factory(tag_number="PIG-001", name="Bacon")
        animal_factory(tag_number="PIG-002", name="Clementine")

        response = farmer_client.get("/animals/")

        assert "PIG-001" in response.text
        assert "Bacon" in response.text
        assert "Clementine" in response.text

    def test_shows_the_active_headcount(self, farmer_client, animal_factory):
        animal_factory(tag_number="PIG-001")
        animal_factory(tag_number="PIG-002", status=AnimalStatus.SOLD)

        response = farmer_client.get("/animals/")

        assert "1 active" in response.text

    def test_search_by_tag(self, farmer_client, animal_factory):
        animal_factory(tag_number="TAG-ALPHA", name="Bacon")
        animal_factory(tag_number="TAG-BRAVO", name="Clementine")

        response = farmer_client.get("/animals/?query=TAG-BRAVO")

        assert "TAG-BRAVO" in response.text
        assert "TAG-ALPHA" not in response.text

    def test_search_by_name(self, farmer_client, animal_factory):
        animal_factory(tag_number="TAG-ALPHA", name="Bacon")
        animal_factory(tag_number="TAG-BRAVO", name="Clementine")

        response = farmer_client.get("/animals/?query=Clementine")

        assert "TAG-BRAVO" in response.text
        assert "TAG-ALPHA" not in response.text

    def test_search_is_case_insensitive(self, farmer_client, animal_factory):
        animal_factory(tag_number="TAG-ALPHA", name="Bacon")

        assert "TAG-ALPHA" in farmer_client.get("/animals/?query=bacon").text

    def test_a_blank_search_is_ignored(self, farmer_client, animal_factory):
        animal_factory(tag_number="TAG-ALPHA")

        response = farmer_client.get("/animals/?query=%20%20")

        assert response.status_code == 200
        assert "TAG-ALPHA" in response.text

    def test_filter_by_status(self, farmer_client, animal_factory):
        animal_factory(tag_number="TAG-ALPHA", status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="TAG-BRAVO", status=AnimalStatus.SOLD)

        response = farmer_client.get("/animals/?status=sold")

        assert "TAG-BRAVO" in response.text
        assert "TAG-ALPHA" not in response.text

    def test_filter_by_pen(self, farmer_client, animal_factory):
        animal_factory(tag_number="TAG-ALPHA", pen="Pen A")
        animal_factory(tag_number="TAG-BRAVO", pen="Pen B")

        response = farmer_client.get("/animals/?pen=Pen B")

        assert "TAG-BRAVO" in response.text
        assert "TAG-ALPHA" not in response.text

    def test_search_and_status_combine(self, farmer_client, animal_factory):
        animal_factory(tag_number="PIG-001", name="Bacon", status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="PIG-002", name="Bacon", status=AnimalStatus.SOLD)

        response = farmer_client.get("/animals/?query=Bacon&status=active")

        assert "PIG-001" in response.text
        assert "PIG-002" not in response.text

    def test_an_unknown_status_filter_is_ignored_rather_than_crashing(
        self, farmer_client, animal_factory
    ):
        animal_factory(tag_number="PIG-001")

        response = farmer_client.get("/animals/?status=purple")

        assert response.status_code == 200
        assert "PIG-001" in response.text

    def test_the_status_filter_all_shows_everything(self, farmer_client, animal_factory):
        animal_factory(tag_number="PIG-001", status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="PIG-002", status=AnimalStatus.SOLD)

        response = farmer_client.get("/animals/?status=all")

        assert "PIG-001" in response.text
        assert "PIG-002" in response.text

    def test_pagination(self, farmer_client, animal_factory):
        for i in range(25):
            animal_factory(tag_number=f"PIG-{i:03d}")

        first = farmer_client.get("/animals/")
        second = farmer_client.get("/animals/?page=2")
        third = farmer_client.get("/animals/?page=3")

        assert "Page 1 of 3" in first.text
        assert "Page 2 of 3" in second.text
        assert "Page 3 of 3" in third.text
        assert "PIG-000" not in second.text
        assert "PIG-000" not in third.text

    def test_an_out_of_range_page_is_clamped_by_the_query_validation(
        self, farmer_client, animal_factory
    ):
        animal_factory()

        response = farmer_client.get("/animals/?page=0", follow_redirects=False)

        assert response.status_code == 422

    def test_a_farmer_only_sees_their_own_herd(
        self, farmer_client, animal_factory, other_user
    ):
        animal_factory(tag_number="MINE")
        animal_factory(owner_id=other_user.id, tag_number="THEIRS")

        response = farmer_client.get("/animals/")

        assert "MINE" in response.text
        assert "THEIRS" not in response.text

    def test_an_admin_sees_every_farmers_herd(
        self, admin_client, animal_factory, other_user
    ):
        animal_factory(tag_number="FARM-A")
        animal_factory(owner_id=other_user.id, tag_number="FARM-B")

        response = admin_client.get("/animals/")

        assert "FARM-A" in response.text
        assert "FARM-B" in response.text

    def test_the_pen_filter_only_lists_the_callers_pens(
        self, farmer_client, animal_factory, other_user
    ):
        animal_factory(tag_number="MINE", pen="Pen A")
        animal_factory(owner_id=other_user.id, tag_number="THEIRS", pen="Pen Z")

        response = farmer_client.get("/animals/")

        assert "Pen A" in response.text
        assert "Pen Z" not in response.text


# --------------------------------------------------------------------------
# registering
# --------------------------------------------------------------------------


class TestAddAnimal:
    def test_registers_an_animal(self, farmer_client, farmer_user):
        response = add_animal(farmer_client, tag_number="PIG-042", name="Brutus")

        assert response.status_code == 303
        assert response.headers["location"] == "/animals/"
        assert count_animals() == 1

        animal = animal_by_tag("PIG-042")
        assert animal.owner_id == farmer_user.id
        assert animal.name == "Brutus"
        assert animal.breed == "Large White"
        assert animal.sex == AnimalSex.FEMALE
        assert animal.status == AnimalStatus.ACTIVE
        assert animal.pen == "Pen A"

    def test_name_is_optional(self, farmer_client):
        add_animal(farmer_client, name="")

        assert animal_by_tag("PIG-001").name is None

    def test_birth_date_is_stored_as_a_calendar_date(self, farmer_client):
        add_animal(farmer_client, birth_date="2025-03-15")

        stored = animal_by_tag("PIG-001").birth_date

        assert isinstance(stored, date)
        assert stored == date(2025, 3, 15)

    def test_acquisition_date_and_source_are_stored(self, farmer_client):
        add_animal(farmer_client, acquisition_date="2025-06-01", source="Mr Otieno")

        animal = animal_by_tag("PIG-001")
        assert animal.acquisition_date == date(2025, 6, 1)
        assert animal.source == "Mr Otieno"

    @pytest.mark.parametrize("sex", [s.value for s in AnimalSex])
    def test_every_sex_is_accepted(self, farmer_client, sex):
        add_animal(farmer_client, sex=sex)

        assert animal_by_tag("PIG-001").sex.value == sex

    @pytest.mark.parametrize("status", [s.value for s in AnimalStatus])
    def test_every_status_is_accepted(self, farmer_client, status):
        add_animal(farmer_client, status=status)

        assert animal_by_tag("PIG-001").status.value == status

    def test_an_unknown_sex_falls_back_to_unknown(self, farmer_client):
        add_animal(farmer_client, sex="confused")

        assert animal_by_tag("PIG-001").sex == AnimalSex.UNKNOWN

    def test_an_unknown_status_falls_back_to_active(self, farmer_client):
        add_animal(farmer_client, status="teleported")

        assert animal_by_tag("PIG-001").status == AnimalStatus.ACTIVE

    def test_requires_authentication(self, client):
        assert add_animal(client).status_code == 303

    def test_rejects_a_duplicate_tag(self, farmer_client, animal_factory):
        """
        the unique constraint used to blow up as an unhandled IntegrityError,
        which the user saw as a 500.
        """

        animal_factory(tag_number="PIG-001")

        response = add_animal(farmer_client, tag_number="PIG-001")

        assert response.status_code == 303
        assert count_animals() == 1
        assert "already in use" in farmer_client.get("/animals/").text

    def test_duplicate_tag_is_case_sensitive(self, farmer_client, animal_factory):
        """tag numbers are handled by the farm, so they should match exactly."""

        animal_factory(tag_number="PIG-001")

        add_animal(farmer_client, tag_number="pig-001")

        assert count_animals() == 2

    def test_the_same_tag_is_allowed_on_another_farm(
        self, farmer_client, animal_factory, other_user
    ):
        animal_factory(owner_id=other_user.id, tag_number="PIG-001")

        add_animal(farmer_client, tag_number="PIG-001")

        assert count_animals() == 2

    def test_rejects_an_invalid_birth_date(self, farmer_client):
        response = add_animal(farmer_client, birth_date="not-a-date")

        assert response.status_code == 303
        assert count_animals() == 0
        assert "not a valid date" in farmer_client.get("/animals/").text

    def test_rejects_an_acquisition_date_before_the_birth_date(self, farmer_client):
        response = add_animal(
            farmer_client, birth_date="2025-06-01", acquisition_date="2024-01-01"
        )

        assert response.status_code == 303
        assert count_animals() == 0
        assert "cannot precede" in farmer_client.get("/animals/").text

    def test_accepts_an_acquisition_date_on_the_birth_date(self, farmer_client):
        add_animal(farmer_client, birth_date="2025-06-01", acquisition_date="2025-06-01")

        assert count_animals() == 1

    def test_rejects_a_blank_tag(self, farmer_client):
        add_animal(farmer_client, tag_number="   ")

        assert count_animals() == 0
        assert "Tag number is required" in farmer_client.get("/animals/").text

    def test_rejects_a_blank_breed(self, farmer_client):
        # an empty form field is dropped by starlette (422); whitespace reaches
        # the route and exercises its own "required" branch.
        add_animal(farmer_client, breed="   ")

        assert count_animals() == 0
        assert "Breed is required" in farmer_client.get("/animals/").text

    def test_an_empty_breed_is_a_framework_validation_error(self, farmer_client):
        response = add_animal(farmer_client, breed="")

        assert response.status_code == 422
        assert count_animals() == 0

    def test_trims_the_tag_and_free_text_fields(self, farmer_client):
        add_animal(
            farmer_client,
            tag_number="  PIG-009  ",
            name="  Spot  ",
            breed="  Duroc  ",
            pen="  Pen C  ",
            source="  Bought  ",
        )

        animal = animal_by_tag("PIG-009")
        assert animal.name == "Spot"
        assert animal.breed == "Duroc"
        assert animal.pen == "Pen C"
        assert animal.source == "Bought"

    def test_a_farmer_may_register_animals(self, farmer_client):
        assert add_animal(farmer_client).status_code == 303

    def test_an_admin_may_register_animals_and_owns_them(self, admin_client, admin_user):
        assert add_animal(admin_client).status_code == 303
        assert animal_by_tag("PIG-001").owner_id == admin_user.id

    def test_a_missing_required_field_is_a_validation_error(self, farmer_client):
        response = farmer_client.post(
            "/api/animals/add",
            data={"tag_number": "PIG-001"},
            follow_redirects=False,
        )

        assert response.status_code == 422


# --------------------------------------------------------------------------
# detail and editing
# --------------------------------------------------------------------------


class TestAnimalDetail:
    def test_shows_the_profile(self, farmer_client, animal_factory):
        animal_id = animal_factory(tag_number="PIG-001", name="Bacon", pen="Pen A")

        response = farmer_client.get(f"/animals/{animal_id}")

        assert response.status_code == 200
        assert "PIG-001" in response.text
        assert "Large White" in response.text
        assert "Pen A" in response.text

    def test_unknown_id_redirects_with_a_message(self, farmer_client):
        response = farmer_client.get("/animals/99999", follow_redirects=True)

        assert response.status_code == 200
        assert "not found" in response.text.lower()

    def test_requires_authentication(self, client, animal_factory):
        animal_id = animal_factory()

        response = client.get(f"/animals/{animal_id}", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"

    def test_shows_money_linked_to_the_animal(
        self, farmer_client, animal_factory, expense_factory, revenue_factory
    ):
        animal_id = animal_factory(tag_number="PIG-007")
        expense_factory("500.00", animal_id=animal_id)
        revenue_factory("45000.00", animal_id=animal_id, buyer="Kijani")

        response = farmer_client.get(f"/animals/{animal_id}")

        assert "500.00" in response.text
        assert "45,000.00" in response.text
        assert "Total spent" in response.text
        assert "Total earned" in response.text

    def test_shows_a_loss_when_spent_more_than_earned(
        self, farmer_client, animal_factory, expense_factory
    ):
        animal_id = animal_factory()
        expense_factory("800.00", animal_id=animal_id)

        response = farmer_client.get(f"/animals/{animal_id}")

        assert "800.00" in response.text
        assert "0.00" in response.text

    def test_a_farmer_cannot_view_another_farmers_animal(
        self, other_client, animal_factory
    ):
        animal_id = animal_factory(tag_number="SECRET")

        response = other_client.get(f"/animals/{animal_id}", follow_redirects=True)

        assert "not found" in response.text.lower()
        assert "SECRET" not in response.text

    def test_an_admin_can_view_another_farmers_animal(
        self, admin_client, animal_factory
    ):
        animal_id = animal_factory(tag_number="PIG-ADMIN")

        response = admin_client.get(f"/animals/{animal_id}")

        assert response.status_code == 200
        assert "PIG-ADMIN" in response.text

    def test_shows_the_current_weight(self, farmer_client, animal_factory):
        animal_id = animal_factory(current_weight=42.5)

        response = farmer_client.get(f"/animals/{animal_id}")

        assert "42.5 kg" in response.text

    def test_an_unweighed_animal_says_so(self, farmer_client, animal_factory):
        animal_id = animal_factory(current_weight=None)

        response = farmer_client.get(f"/animals/{animal_id}")

        assert "Not weighed" in response.text


class TestUpdateAnimal:
    def test_updates_the_profile(self, farmer_client, animal_factory):
        animal_id = animal_factory(tag_number="PIG-001", name="Bacon")

        response = farmer_client.post(
            f"/api/animals/{animal_id}/edit",
            data={
                "tag_number": "PIG-001",
                "name": "Bacon Jr",
                "breed": "Duroc",
                "sex": "male",
                "status": "sold",
                "birth_date": "2025-01-01",
                "acquisition_date": "",
                "source": "",
                "pen": "Pen C",
            },
            follow_redirects=False,
        )

        assert response.status_code == 303

        animal = animal_by_id(animal_id)
        assert animal.name == "Bacon Jr"
        assert animal.breed == "Duroc"
        assert animal.sex == AnimalSex.MALE
        assert animal.status == AnimalStatus.SOLD
        assert animal.pen == "Pen C"

    def test_can_change_the_tag(self, farmer_client, animal_factory):
        animal_id = animal_factory(tag_number="PIG-001")

        farmer_client.post(
            f"/api/animals/{animal_id}/edit",
            data={
                "tag_number": "PIG-999",
                "breed": "Large White",
                "sex": "female",
                "status": "active",
            },
        )

        assert animal_by_id(animal_id).tag_number == "PIG-999"

    def test_rejects_a_tag_belonging_to_another_animal(
        self, farmer_client, animal_factory
    ):
        animal_factory(tag_number="PIG-001")
        second_id = animal_factory(tag_number="PIG-002")

        response = farmer_client.post(
            f"/api/animals/{second_id}/edit",
            data={
                "tag_number": "PIG-001",
                "breed": "Large White",
                "sex": "female",
                "status": "active",
            },
            follow_redirects=True,
        )

        assert "already in use" in response.text
        assert animal_by_id(second_id).tag_number == "PIG-002"

    def test_keeping_the_same_tag_is_allowed(self, farmer_client, animal_factory):
        """
        saving a form without changing the tag must not collide with the animal's
        own row.
        """

        animal_id = animal_factory(tag_number="PIG-001")

        response = farmer_client.post(
            f"/api/animals/{animal_id}/edit",
            data={
                "tag_number": "PIG-001",
                "breed": "Duroc",
                "sex": "female",
                "status": "active",
            },
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert animal_by_id(animal_id).breed == "Duroc"

    def test_rejects_an_invalid_birth_date(self, farmer_client, animal_factory):
        animal_id = animal_factory()

        response = farmer_client.post(
            f"/api/animals/{animal_id}/edit",
            data={
                "tag_number": "PIG-001",
                "breed": "Duroc",
                "sex": "female",
                "status": "active",
                "birth_date": "not-a-date",
            },
            follow_redirects=True,
        )

        assert "not a valid date" in response.text
        assert animal_by_id(animal_id).birth_date != "not-a-date"

    def test_rejects_an_acquisition_date_before_the_birth_date(
        self, farmer_client, animal_factory
    ):
        animal_id = animal_factory()

        response = farmer_client.post(
            f"/api/animals/{animal_id}/edit",
            data={
                "tag_number": "PIG-001",
                "breed": "Duroc",
                "sex": "female",
                "status": "active",
                "birth_date": "2025-06-01",
                "acquisition_date": "2024-01-01",
            },
            follow_redirects=True,
        )

        assert "cannot precede" in response.text

    def test_requires_authentication(self, client, animal_factory):
        animal_id = animal_factory()

        response = client.post(
            f"/api/animals/{animal_id}/edit",
            data={
                "tag_number": "X",
                "breed": "Y",
                "sex": "female",
                "status": "active",
            },
            follow_redirects=False,
        )

        assert response.status_code == 303

    def test_a_farmer_cannot_edit_another_farmers_animal(
        self, other_client, animal_factory
    ):
        animal_id = animal_factory(tag_number="PIG-001")

        response = other_client.post(
            f"/api/animals/{animal_id}/edit",
            data={
                "tag_number": "HIJACKED",
                "breed": "Duroc",
                "sex": "female",
                "status": "active",
            },
            follow_redirects=True,
        )

        assert "not found" in response.text.lower()
        assert animal_by_id(animal_id).tag_number == "PIG-001"

    def test_an_unknown_animal_redirects(self, farmer_client):
        response = farmer_client.post(
            "/api/animals/99999/edit",
            data={
                "tag_number": "PIG-001",
                "breed": "Duroc",
                "sex": "female",
                "status": "active",
            },
            follow_redirects=True,
        )

        assert "not found" in response.text.lower()


# --------------------------------------------------------------------------
# weight logs and ADG
# --------------------------------------------------------------------------


class TestWeightLogs:
    def test_logs_a_weight(self, farmer_client, animal_factory):
        animal_id = animal_factory(tag_number="PIG-001", current_weight=None)

        response = log_weight(farmer_client, animal_id, weight_kg="42.5")

        assert response.status_code == 303

        with TestingSessionLocal() as db:
            assert db.query(WeightLog).count() == 1
            assert db.query(WeightLog).one().weight_kg == 42.5

    def test_updates_the_denormalised_current_weight(self, farmer_client, animal_factory):
        animal_id = animal_factory(current_weight=None)

        log_weight(farmer_client, animal_id, weight_kg="42.5")

        assert animal_by_id(animal_id).current_weight == 42.5

    def test_defaults_the_date_to_today(self, farmer_client, animal_factory):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id)

        with TestingSessionLocal() as db:
            assert db.query(WeightLog).one().recorded_on == TODAY

    def test_accepts_an_explicit_date(self, farmer_client, animal_factory):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, recorded_on="2025-04-01")

        with TestingSessionLocal() as db:
            assert db.query(WeightLog).one().recorded_on == date(2025, 4, 1)

    def test_notes_are_stored(self, farmer_client, animal_factory):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, notes="Slightly limping")

        with TestingSessionLocal() as db:
            assert db.query(WeightLog).one().notes == "Slightly limping"

    def test_blank_notes_become_null(self, farmer_client, animal_factory):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, notes="   ")

        with TestingSessionLocal() as db:
            assert db.query(WeightLog).one().notes is None

    def test_requires_authentication(self, client, animal_factory):
        animal_id = animal_factory()

        assert log_weight(client, animal_id).status_code == 303

    @pytest.mark.parametrize("bad", ["0", "-5", "0.0", "-0.1"])
    def test_rejects_a_non_positive_weight(self, farmer_client, animal_factory, bad):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, weight_kg=bad)

        with TestingSessionLocal() as db:
            assert db.query(WeightLog).count() == 0

    @pytest.mark.parametrize("bad", ["heavy", "", "  ", "fifty kg", "1,2"])
    def test_rejects_a_non_numeric_weight(self, farmer_client, animal_factory, bad):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, weight_kg=bad)

        with TestingSessionLocal() as db:
            assert db.query(WeightLog).count() == 0

    def test_rejects_an_implausible_weight(self, farmer_client, animal_factory):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, weight_kg="5000")

        with TestingSessionLocal() as db:
            assert db.query(WeightLog).count() == 0

    def test_accepts_the_maximum_weight(self, farmer_client, animal_factory):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, weight_kg="1000")

        with TestingSessionLocal() as db:
            assert db.query(WeightLog).count() == 1

    def test_rejects_just_above_the_maximum_weight(
        self, farmer_client, animal_factory
    ):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, weight_kg="1000.1")

        with TestingSessionLocal() as db:
            assert db.query(WeightLog).count() == 0

    def test_rejects_an_invalid_date(self, farmer_client, animal_factory):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, recorded_on="last tuesday")

        with TestingSessionLocal() as db:
            assert db.query(WeightLog).count() == 0

    def test_unknown_animal_redirects(self, farmer_client):
        response = log_weight(farmer_client, 99999, follow_redirects=True)

        assert "not found" in response.text.lower()

    def test_a_farmer_cannot_weigh_another_farmers_animal(
        self, other_client, animal_factory
    ):
        animal_id = animal_factory()

        response = log_weight(other_client, animal_id, follow_redirects=True)

        assert "not found" in response.text.lower()

        with TestingSessionLocal() as db:
            assert db.query(WeightLog).count() == 0

    def test_deleting_a_log_recomputes_the_current_weight(
        self, farmer_client, animal_factory
    ):
        animal_id = animal_factory(current_weight=None)

        log_weight(farmer_client, animal_id, weight_kg="40.0", recorded_on="2025-01-01")
        log_weight(farmer_client, animal_id, weight_kg="50.0", recorded_on="2025-02-01")
        assert animal_by_id(animal_id).current_weight == 50.0

        with TestingSessionLocal() as db:
            newest = db.query(WeightLog).filter(WeightLog.weight_kg == 50.0).one()
            newest_id = newest.id

        farmer_client.post(
            f"/api/animals/{animal_id}/weights/{newest_id}/delete",
            follow_redirects=False,
        )

        assert animal_by_id(animal_id).current_weight == 40.0

    def test_deleting_the_only_log_clears_the_weight(
        self, farmer_client, animal_factory
    ):
        animal_id = animal_factory(current_weight=None)

        log_weight(farmer_client, animal_id, weight_kg="40.0")

        with TestingSessionLocal() as db:
            log_id = db.query(WeightLog).one().id

        farmer_client.post(
            f"/api/animals/{animal_id}/weights/{log_id}/delete",
            follow_redirects=False,
        )

        assert animal_by_id(animal_id).current_weight is None

    def test_cannot_delete_another_animals_log(self, farmer_client, animal_factory):
        first = animal_factory(tag_number="PIG-001")
        second = animal_factory(tag_number="PIG-002")
        log_weight(farmer_client, second, weight_kg="50.0")

        with TestingSessionLocal() as db:
            log_id = db.query(WeightLog).one().id

        farmer_client.post(
            f"/api/animals/{first}/weights/{log_id}/delete",
            follow_redirects=False,
        )

        with TestingSessionLocal() as db:
            assert db.query(WeightLog).count() == 1

    def test_deleting_an_unknown_log_is_harmless(
        self, farmer_client, animal_factory
    ):
        animal_id = animal_factory()

        response = farmer_client.post(
            f"/api/animals/{animal_id}/weights/99999/delete",
            follow_redirects=True,
        )

        assert response.status_code == 200
        assert "already been removed" in response.text


class TestAverageDailyGain:
    def test_first_log_has_no_adg(self, animal_factory):
        animal_id = animal_factory()

        with TestingSessionLocal() as db:
            db.add(
                WeightLog(
                    animal_id=animal_id,
                    recorded_on=date(2025, 1, 1),
                    weight_kg=30.0,
                )
            )
            db.commit()

        entries = async_call(animal_service.weight_history, animal_id)

        assert entries[0].adg is None
        assert entries[0].gain_kg is None
        assert entries[0].days_elapsed is None

    def test_computes_gain_over_the_interval(self, animal_factory):
        """
        10 kg in 20 days is 0.5 kg/day, which is what a farmer means by ADG.
        """

        animal_id = animal_factory()

        with TestingSessionLocal() as db:
            db.add(
                WeightLog(
                    animal_id=animal_id,
                    recorded_on=date(2025, 1, 1),
                    weight_kg=30.0,
                )
            )
            db.add(
                WeightLog(
                    animal_id=animal_id,
                    recorded_on=date(2025, 1, 21),
                    weight_kg=40.0,
                )
            )
            db.commit()

        entries = async_call(animal_service.weight_history, animal_id)

        assert entries[1].adg == pytest.approx(0.5)
        assert entries[1].gain_kg == pytest.approx(10.0)
        assert entries[1].days_elapsed == 20

    def test_history_is_oldest_first(self, animal_factory):
        animal_id = animal_factory()

        with TestingSessionLocal() as db:
            db.add(
                WeightLog(
                    animal_id=animal_id,
                    recorded_on=date(2025, 3, 1),
                    weight_kg=50.0,
                )
            )
            db.add(
                WeightLog(
                    animal_id=animal_id,
                    recorded_on=date(2025, 1, 1),
                    weight_kg=30.0,
                )
            )
            db.commit()

        entries = async_call(animal_service.weight_history, animal_id)

        assert [e.recorded_on for e in entries] == [date(2025, 1, 1), date(2025, 3, 1)]

    def test_two_weighings_on_the_same_day_yield_no_adg(self, animal_factory):
        """the day divisor would be zero, so no gain is reported for that pair."""

        animal_id = animal_factory()

        with TestingSessionLocal() as db:
            db.add(
                WeightLog(
                    animal_id=animal_id,
                    recorded_on=date(2025, 1, 1),
                    weight_kg=30.0,
                )
            )
            db.add(
                WeightLog(
                    animal_id=animal_id,
                    recorded_on=date(2025, 1, 1),
                    weight_kg=31.0,
                )
            )
            db.commit()

        entries = async_call(animal_service.weight_history, animal_id)

        assert len(entries) == 2
        assert entries[1].adg is None
        assert entries[1].days_elapsed is None

    def test_weight_loss_shows_a_negative_adg(self, animal_factory):
        animal_id = animal_factory()

        with TestingSessionLocal() as db:
            db.add(
                WeightLog(
                    animal_id=animal_id,
                    recorded_on=date(2025, 1, 1),
                    weight_kg=40.0,
                )
            )
            db.add(
                WeightLog(
                    animal_id=animal_id,
                    recorded_on=date(2025, 1, 11),
                    weight_kg=35.0,
                )
            )
            db.commit()

        entries = async_call(animal_service.weight_history, animal_id)

        assert entries[1].adg == pytest.approx(-0.5)
        assert entries[1].gain_kg == pytest.approx(-5.0)

    def test_empty_history(self, animal_factory):
        animal_id = animal_factory()

        assert async_call(animal_service.weight_history, animal_id) == []

    def test_the_detail_page_reports_adg_in_grams(self, farmer_client, animal_factory):
        animal_id = animal_factory()

        log_weight(
            farmer_client, animal_id, weight_kg="30.0", recorded_on="2025-01-01"
        )
        log_weight(
            farmer_client, animal_id, weight_kg="40.0", recorded_on="2025-01-21"
        )

        response = farmer_client.get(f"/animals/{animal_id}")

        assert "500 g/day" in response.text

    def test_one_weighing_shows_the_baseline_hint(self, farmer_client, animal_factory):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, weight_kg="30.0")

        response = farmer_client.get(f"/animals/{animal_id}")

        assert "Need 2 weighings" in response.text


class TestHerdCounts:
    def test_counts_by_status(self, animal_factory):
        animal_factory(tag_number="PIG-001", status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="PIG-002", status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="PIG-003", status=AnimalStatus.SOLD)

        counts = async_call(animal_service.count_by_status, None)

        assert counts[AnimalStatus.ACTIVE] == 2
        assert counts[AnimalStatus.SOLD] == 1
        assert counts[AnimalStatus.CULLED] == 0

    def test_active_count_ignores_sold_animals(self, animal_factory):
        animal_factory(tag_number="PIG-001", status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="PIG-002", status=AnimalStatus.SOLD)
        animal_factory(tag_number="PIG-003", status=AnimalStatus.DECEASED)

        assert async_call(animal_service.active_count, None) == 1

    def test_average_weight_of_the_active_herd(self, animal_factory):
        animal_factory(tag_number="PIG-001", status=AnimalStatus.ACTIVE, current_weight=40.0)
        animal_factory(tag_number="PIG-002", status=AnimalStatus.ACTIVE, current_weight=60.0)
        animal_factory(tag_number="PIG-003", status=AnimalStatus.SOLD, current_weight=999.0)

        assert async_call(animal_service.average_current_weight, None) == pytest.approx(50.0)

    def test_average_weight_is_none_when_nothing_is_weighed(self, animal_factory):
        animal_factory(current_weight=None)

        assert async_call(animal_service.average_current_weight, None) is None

    def test_counts_are_scoped_to_one_farmer(self, animal_factory, farmer_user, other_user):
        animal_factory(tag_number="PIG-001", status=AnimalStatus.ACTIVE)
        animal_factory(owner_id=other_user.id, tag_number="PIG-002", status=AnimalStatus.ACTIVE)

        counts = async_call(animal_service.count_by_status, farmer_user.id)

        assert counts[AnimalStatus.ACTIVE] == 1


# --------------------------------------------------------------------------
# deletion
# --------------------------------------------------------------------------


class TestDeleteAnimal:
    def test_deletes_an_animal(self, farmer_client, animal_factory):
        animal_id = animal_factory()

        response = farmer_client.post(
            f"/api/animals/delete/{animal_id}", follow_redirects=False
        )

        assert response.status_code == 303
        assert count_animals() == 0

    def test_deletes_its_weight_logs(self, farmer_client, animal_factory):
        animal_id = animal_factory()
        log_weight(farmer_client, animal_id, weight_kg="40.0")

        farmer_client.post(f"/api/animals/delete/{animal_id}", follow_redirects=False)

        with TestingSessionLocal() as db:
            assert db.query(WeightLog).count() == 0

    def test_refuses_when_financial_records_reference_it(
        self, farmer_client, animal_factory, expense_factory
    ):
        """
        the animal_id on a ledger entry is ON DELETE SET NULL, so deleting the
        animal would erase the record of money genuinely spent on it. we refuse
        and suggest marking it sold or culled instead.
        """

        animal_id = animal_factory()
        expense_factory("500.00", animal_id=animal_id)

        response = farmer_client.post(
            f"/api/animals/delete/{animal_id}", follow_redirects=True
        )

        assert response.status_code == 200
        assert count_animals() == 1
        assert "financial records" in response.text

    def test_refuses_when_revenue_references_it(
        self, farmer_client, animal_factory, revenue_factory
    ):
        animal_id = animal_factory()
        revenue_factory("45000.00", animal_id=animal_id)

        farmer_client.post(f"/api/animals/delete/{animal_id}", follow_redirects=False)

        assert count_animals() == 1

    def test_deleting_an_unknown_id_is_harmless(self, farmer_client):
        response = farmer_client.post(
            "/api/animals/delete/99999", follow_redirects=True
        )

        assert response.status_code == 200
        assert "already been removed" in response.text

    def test_requires_authentication(self, client, animal_factory):
        animal_id = animal_factory()

        client.post(f"/api/animals/delete/{animal_id}", follow_redirects=False)

        assert count_animals() == 1

    def test_a_farmer_cannot_delete_another_farmers_animal(
        self, other_client, animal_factory
    ):
        animal_id = animal_factory()

        other_client.post(f"/api/animals/delete/{animal_id}", follow_redirects=False)

        assert count_animals() == 1

    def test_an_admin_can_delete_a_farmers_animal(
        self, admin_client, animal_factory
    ):
        animal_id = animal_factory()

        admin_client.post(f"/api/animals/delete/{animal_id}", follow_redirects=False)

        assert count_animals() == 0


# --------------------------------------------------------------------------
# images
# --------------------------------------------------------------------------


class TestAnimalImages:
    def test_an_invalid_file_is_rejected(self, farmer_client, animal_factory):
        animal_id = animal_factory()

        response = farmer_client.post(
            f"/api/animals/{animal_id}/images/upload",
            files={"file": ("notes.txt", b"not an image", "text/plain")},
            follow_redirects=True,
        )

        assert "Invalid image file" in response.text

        with TestingSessionLocal() as db:
            assert db.query(AnimalImage).count() == 0

    def test_a_valid_image_is_appended_to_the_gallery(
        self, farmer_client, animal_factory, monkeypatch
    ):
        animal_id = animal_factory()
        stored: list[tuple[bytes, str]] = []

        async def fake_store(content: bytes, filename: str) -> None:
            stored.append((content, filename))

        monkeypatch.setattr(
            animals_api, "_process_image", lambda _b: (b"webp", "pig.webp")
        )
        monkeypatch.setattr(animals_api, "store_animal_image", fake_store)

        response = farmer_client.post(
            f"/api/animals/{animal_id}/images/upload",
            files={"file": ("pig.png", b"raw", "image/png")},
            follow_redirects=True,
        )

        assert "Animal image uploaded" in response.text
        assert stored == [(b"webp", "pig.webp")]

        with TestingSessionLocal() as db:
            image = db.query(AnimalImage).one()
            assert image.animal_id == animal_id
            assert image.image_file == "pig.webp"

    def test_an_image_can_be_deleted(self, farmer_client, animal_factory, monkeypatch):
        animal_id = animal_factory()

        async def fake_delete(_filename: str) -> None:
            return None

        with TestingSessionLocal() as db:
            image = AnimalImage(animal_id=animal_id, image_file="pig.webp")
            db.add(image)
            db.commit()
            db.refresh(image)
            image_id = image.id

        monkeypatch.setattr(animals_api, "delete_image", fake_delete)

        response = farmer_client.post(
            f"/api/animals/{animal_id}/images/{image_id}/delete",
            follow_redirects=True,
        )

        assert "Animal image deleted" in response.text

        with TestingSessionLocal() as db:
            assert db.query(AnimalImage).count() == 0

    def test_an_image_belonging_to_another_animal_cannot_be_deleted(
        self, farmer_client, animal_factory
    ):
        first = animal_factory(tag_number="PIG-001")
        second = animal_factory(tag_number="PIG-002")

        with TestingSessionLocal() as db:
            image = AnimalImage(animal_id=second, image_file="pig.webp")
            db.add(image)
            db.commit()
            db.refresh(image)
            image_id = image.id

        response = farmer_client.post(
            f"/api/animals/{first}/images/{image_id}/delete",
            follow_redirects=True,
        )

        assert "Could not delete image" in response.text

        with TestingSessionLocal() as db:
            assert db.query(AnimalImage).count() == 1

    def test_a_farmer_cannot_upload_to_another_farmers_animal(
        self, other_client, animal_factory
    ):
        animal_id = animal_factory()

        response = other_client.post(
            f"/api/animals/{animal_id}/images/upload",
            files={"file": ("pig.png", b"raw", "image/png")},
            follow_redirects=True,
        )

        assert "not found" in response.text.lower()

        with TestingSessionLocal() as db:
            assert db.query(AnimalImage).count() == 0
