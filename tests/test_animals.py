"""
tests for herd management and weight/growth tracking.

covers MVP section 2.B: identification and tagging, animal profiles, weight and
growth logs, and pen assignment.
"""

from datetime import date, timedelta

import pytest

from src.database.models import Animal, WeightLog
from src.schemas.animals import AnimalSex, AnimalStatus
from src.services import animal_service
from tests.conftest import TestingSessionLocal

TODAY = date.today()


def count_animals() -> int:
    with TestingSessionLocal() as db:
        return db.query(Animal).count()


def animal_by_tag(tag: str) -> Animal:
    with TestingSessionLocal() as db:
        return db.query(Animal).filter(Animal.tag_number == tag).one()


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

    return client.post("/animals/add", data=data, follow_redirects=False)


def log_weight(client, animal_id: int, **overrides):
    data = {"weight_kg": "50.0", "recorded_on": "", "notes": ""}
    data.update(overrides)

    return client.post(
        f"/animals/{animal_id}/weights", data=data, follow_redirects=False
    )


# --------------------------------------------------------------------------
# listing
# --------------------------------------------------------------------------


class TestListAnimals:
    def test_requires_authentication(self, client):
        response = client.get("/animals/", follow_redirects=False)

        assert response.status_code == 303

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

        response = farmer_client.get("/animals/?q=TAG-BRAVO")

        assert "TAG-BRAVO" in response.text
        assert "TAG-ALPHA" not in response.text

    def test_search_by_name(self, farmer_client, animal_factory):
        animal_factory(tag_number="TAG-ALPHA", name="Bacon")
        animal_factory(tag_number="TAG-BRAVO", name="Clementine")

        response = farmer_client.get("/animals/?q=Clementine")

        assert "TAG-BRAVO" in response.text
        assert "TAG-ALPHA" not in response.text

    def test_search_is_case_insensitive(self, farmer_client, animal_factory):
        animal_factory(tag_number="TAG-ALPHA", name="Bacon")

        assert "TAG-ALPHA" in farmer_client.get("/animals/?q=bacon").text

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

    def test_an_unknown_status_filter_is_ignored_rather_than_crashing(
        self, farmer_client, animal_factory
    ):
        animal_factory(tag_number="PIG-001")

        response = farmer_client.get("/animals/?status=purple")

        assert response.status_code == 200
        assert "PIG-001" in response.text

    def test_pagination(self, farmer_client, animal_factory):
        for i in range(30):
            animal_factory(tag_number=f"PIG-{i:03d}")

        first = farmer_client.get("/animals/")
        second = farmer_client.get("/animals/?page=2")

        assert "Page 1 of 2" in first.text
        assert "Page 2 of 2" in second.text
        assert "PIG-000" not in second.text


# --------------------------------------------------------------------------
# registering
# --------------------------------------------------------------------------


class TestAddAnimal:
    def test_registers_an_animal(self, farmer_client, db):
        response = add_animal(farmer_client, tag_number="PIG-042", name="Brutus")

        assert response.status_code == 303
        assert count_animals() == 1

        animal = db.query(Animal).one()
        assert animal.tag_number == "PIG-042"
        assert animal.name == "Brutus"
        assert animal.breed == "Large White"
        assert animal.sex == AnimalSex.FEMALE
        assert animal.status == AnimalStatus.ACTIVE
        assert animal.pen == "Pen A"

    def test_name_is_optional(self, farmer_client, db):
        add_animal(farmer_client, name="")

        assert db.query(Animal).one().name is None

    def test_birth_date_is_stored_as_a_calendar_date(self, farmer_client, db):
        """
        the original column was DateTime while the controller assigned a
        datetime.date to it. verifying the type comes back as a date closes that
        gap.
        """

        add_animal(farmer_client, birth_date="2025-03-15")

        stored = db.query(Animal).one().birth_date

        assert isinstance(stored, date)
        assert stored == date(2025, 3, 15)

    def test_acquisition_date_and_source_are_stored(self, farmer_client, db):
        add_animal(farmer_client, acquisition_date="2025-06-01", source="Mr Otieno")

        animal = db.query(Animal).one()
        assert animal.acquisition_date == date(2025, 6, 1)
        assert animal.source == "Mr Otieno"

    @pytest.mark.parametrize("sex", [s.value for s in AnimalSex])
    def test_every_sex_is_accepted(self, farmer_client, db, sex):
        add_animal(farmer_client, sex=sex)

        assert db.query(Animal).one().sex.value == sex

    @pytest.mark.parametrize("status", [s.value for s in AnimalStatus])
    def test_every_status_is_accepted(self, farmer_client, db, status):
        add_animal(farmer_client, status=status)

        assert db.query(Animal).one().status.value == status

    def test_an_unknown_sex_falls_back_to_unknown(self, farmer_client, db):
        add_animal(farmer_client, sex="confused")

        assert db.query(Animal).one().sex == AnimalSex.UNKNOWN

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
        """tag numbers are handled by the farm, so they should match exactly"""

        animal_factory(tag_number="PIG-001")

        add_animal(farmer_client, tag_number="pig-001")

        assert count_animals() == 2

    def test_rejects_an_invalid_birth_date(self, farmer_client):
        add_animal(farmer_client, birth_date="not-a-date")

        assert count_animals() == 0

    def test_rejects_an_acquisition_date_before_the_birth_date(self, farmer_client):
        response = add_animal(
            farmer_client, birth_date="2025-06-01", acquisition_date="2024-01-01"
        )

        assert response.status_code == 303
        assert count_animals() == 0
        assert "cannot precede" in farmer_client.get("/animals/").text

    def test_rejects_a_blank_tag(self, farmer_client):
        add_animal(farmer_client, tag_number="   ")

        assert count_animals() == 0

    def test_rejects_a_blank_breed(self, farmer_client):
        add_animal(farmer_client, breed="")

        assert count_animals() == 0

    def test_a_farmer_may_register_animals(self, farmer_client):
        assert add_animal(farmer_client).status_code == 303

    def test_an_admin_may_register_animals(self, admin_client):
        assert add_animal(admin_client).status_code == 303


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
        response = farmer_client.get("/animals/99999", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/animals/"

    def test_requires_authentication(self, client, animal_factory):
        animal_id = animal_factory()

        response = client.get(f"/animals/{animal_id}", follow_redirects=False)

        assert response.status_code == 303

    def test_shows_money_linked_to_the_animal(
        self, farmer_client, animal_factory, expense_factory, revenue_factory
    ):
        animal_id = animal_factory(tag_number="PIG-007")
        expense_factory("500.00", animal_id=animal_id)
        revenue_factory("45000.00", animal_id=animal_id, buyer="Kijani")

        response = farmer_client.get(f"/animals/{animal_id}")

        assert "500.00" in response.text
        assert "45,000.00" in response.text

    def test_shows_a_loss_when_spent_more_than_earned(
        self, farmer_client, animal_factory, expense_factory
    ):
        animal_id = animal_factory()
        expense_factory("800.00", animal_id=animal_id)

        response = farmer_client.get(f"/animals/{animal_id}")

        assert "Spent on" in response.text
        assert "800.00" in response.text


class TestUpdateAnimal:
    def test_updates_the_profile(self, farmer_client, animal_factory, db):
        animal_id = animal_factory(tag_number="PIG-001", name="Bacon")

        response = farmer_client.post(
            f"/animals/{animal_id}/edit",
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

        animal = db.get(Animal, animal_id)
        assert animal.name == "Bacon Jr"
        assert animal.breed == "Duroc"
        assert animal.sex == AnimalSex.MALE
        assert animal.status == AnimalStatus.SOLD
        assert animal.pen == "Pen C"

    def test_can_change_the_tag(self, farmer_client, animal_factory, db):
        animal_id = animal_factory(tag_number="PIG-001")

        farmer_client.post(
            f"/animals/{animal_id}/edit",
            data={
                "tag_number": "PIG-999",
                "breed": "Large White",
                "sex": "female",
                "status": "active",
            },
        )

        assert db.get(Animal, animal_id).tag_number == "PIG-999"

    def test_rejects_a_tag_belonging_to_another_animal(
        self, farmer_client, animal_factory, db
    ):
        animal_factory(tag_number="PIG-001")
        second_id = animal_factory(tag_number="PIG-002")

        farmer_client.post(
            f"/animals/{second_id}/edit",
            data={
                "tag_number": "PIG-001",
                "breed": "Large White",
                "sex": "female",
                "status": "active",
            },
        )

        assert db.get(Animal, second_id).tag_number == "PIG-002"

    def test_keeping_the_same_tag_is_allowed(self, farmer_client, animal_factory, db):
        """
        saving a form without changing the tag must not collide with the animal's
        own row.
        """

        animal_id = animal_factory(tag_number="PIG-001")

        response = farmer_client.post(
            f"/animals/{animal_id}/edit",
            data={
                "tag_number": "PIG-001",
                "breed": "Duroc",
                "sex": "female",
                "status": "active",
            },
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert db.get(Animal, animal_id).breed == "Duroc"

    def test_requires_authentication(self, client, animal_factory):
        animal_id = animal_factory()

        response = client.post(
            f"/animals/{animal_id}/edit",
            data={"tag_number": "X", "breed": "Y", "sex": "female", "status": "active"},
            follow_redirects=False,
        )

        assert response.status_code == 303


# --------------------------------------------------------------------------
# weight logs and ADG
# --------------------------------------------------------------------------


class TestWeightLogs:
    def test_logs_a_weight(self, farmer_client, animal_factory, db):
        animal_id = animal_factory(tag_number="PIG-001", current_weight=None)

        response = log_weight(farmer_client, animal_id, weight_kg="42.5")

        assert response.status_code == 303
        assert db.query(WeightLog).count() == 1
        assert db.query(WeightLog).one().weight_kg == 42.5

    def test_updates_the_denormalised_current_weight(self, farmer_client, animal_factory, db):
        animal_id = animal_factory(current_weight=None)

        log_weight(farmer_client, animal_id, weight_kg="42.5")

        assert db.get(Animal, animal_id).current_weight == 42.5

    def test_defaults_the_date_to_today(self, farmer_client, animal_factory, db):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id)

        assert db.query(WeightLog).one().recorded_on == TODAY

    def test_accepts_an_explicit_date(self, farmer_client, animal_factory, db):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, recorded_on="2025-04-01")

        assert db.query(WeightLog).one().recorded_on == date(2025, 4, 1)

    def test_notes_are_stored(self, farmer_client, animal_factory, db):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, notes="Slightly limping")

        assert db.query(WeightLog).one().notes == "Slightly limping"

    def test_requires_authentication(self, client, animal_factory):
        animal_id = animal_factory()

        assert log_weight(client, animal_id).status_code == 303

    @pytest.mark.parametrize("bad", ["0", "-5", "0.0"])
    def test_rejects_a_non_positive_weight(self, farmer_client, animal_factory, db, bad):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, weight_kg=bad)

        assert db.query(WeightLog).count() == 0

    @pytest.mark.parametrize("bad", ["heavy", "", "  ", "fifty kg"])
    def test_rejects_a_non_numeric_weight(self, farmer_client, animal_factory, db, bad):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, weight_kg=bad)

        assert db.query(WeightLog).count() == 0

    def test_rejects_an_implausible_weight(self, farmer_client, animal_factory, db):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, weight_kg="5000")

        assert db.query(WeightLog).count() == 0

    def test_rejects_an_invalid_date(self, farmer_client, animal_factory, db):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, recorded_on="last tuesday")

        assert db.query(WeightLog).count() == 0

    def test_unknown_animal_redirects(self, farmer_client):
        response = log_weight(farmer_client, 99999)

        assert response.status_code == 303

    def test_deleting_a_log_recomputes_the_current_weight(
        self, farmer_client, animal_factory, db
    ):
        animal_id = animal_factory(current_weight=None)

        log_weight(farmer_client, animal_id, weight_kg="40.0", recorded_on="2025-01-01")
        log_weight(farmer_client, animal_id, weight_kg="50.0", recorded_on="2025-02-01")
        assert db.get(Animal, animal_id).current_weight == 50.0

        newest = db.query(WeightLog).filter(WeightLog.weight_kg == 50.0).one()
        farmer_client.post(
            f"/animals/{animal_id}/weights/{newest.id}/delete", follow_redirects=False
        )

        assert db.get(Animal, animal_id).current_weight == 40.0

    def test_deleting_the_only_log_clears_the_weight(self, farmer_client, animal_factory, db):
        animal_id = animal_factory(current_weight=None)

        log_weight(farmer_client, animal_id, weight_kg="40.0")
        log_id = db.query(WeightLog).one().id

        farmer_client.post(f"/animals/{animal_id}/weights/{log_id}/delete", follow_redirects=False)

        assert db.get(Animal, animal_id).current_weight is None

    def test_cannot_delete_another_animals_log(self, farmer_client, animal_factory, db):
        first = animal_factory(tag_number="PIG-001")
        second = animal_factory(tag_number="PIG-002")
        log_weight(farmer_client, second, weight_kg="50.0")
        log_id = db.query(WeightLog).one().id

        farmer_client.post(f"/animals/{first}/weights/{log_id}/delete", follow_redirects=False)

        assert db.query(WeightLog).count() == 1


class TestAverageDailyGain:
    def test_first_log_has_no_adg(self, db, animal_factory):
        animal_id = animal_factory()

        with TestingSessionLocal() as session:
            session.add(WeightLog(animal_id=animal_id, recorded_on=date(2025, 1, 1), weight_kg=30.0))
            session.commit()

            entries = animal_service.weight_history(session, animal_id)

        assert entries[0].adg is None
        assert entries[0].gain_kg is None
        assert entries[0].days_elapsed is None

    def test_computes_gain_over_the_interval(self, db, animal_factory):
        """
        10 kg in 20 days is 0.5 kg/day, which is what a farmer means by ADG.
        """

        animal_id = animal_factory()

        with TestingSessionLocal() as session:
            session.add(WeightLog(animal_id=animal_id, recorded_on=date(2025, 1, 1), weight_kg=30.0))
            session.add(WeightLog(animal_id=animal_id, recorded_on=date(2025, 1, 21), weight_kg=40.0))
            session.commit()

            entries = animal_service.weight_history(session, animal_id)

        assert entries[1].adg == pytest.approx(0.5)
        assert entries[1].gain_kg == pytest.approx(10.0)
        assert entries[1].days_elapsed == 20

    def test_history_is_oldest_first(self, db, animal_factory):
        animal_id = animal_factory()

        with TestingSessionLocal() as session:
            session.add(WeightLog(animal_id=animal_id, recorded_on=date(2025, 3, 1), weight_kg=50.0))
            session.add(WeightLog(animal_id=animal_id, recorded_on=date(2025, 1, 1), weight_kg=30.0))
            session.commit()

            entries = animal_service.weight_history(session, animal_id)

        assert [e.recorded_on for e in entries] == [date(2025, 1, 1), date(2025, 3, 1)]

    def test_two_weighings_on_the_same_day_yield_no_adg(self, db, animal_factory):
        """the day divisor would be zero, so no gain is reported for that pair"""

        animal_id = animal_factory()

        with TestingSessionLocal() as session:
            session.add(WeightLog(animal_id=animal_id, recorded_on=date(2025, 1, 1), weight_kg=30.0))
            session.add(WeightLog(animal_id=animal_id, recorded_on=date(2025, 1, 1), weight_kg=31.0))
            session.commit()

            entries = animal_service.weight_history(session, animal_id)

        assert len(entries) == 2
        assert entries[1].adg is None

    def test_weight_loss_shows_a_negative_adg(self, db, animal_factory):
        animal_id = animal_factory()

        with TestingSessionLocal() as session:
            session.add(WeightLog(animal_id=animal_id, recorded_on=date(2025, 1, 1), weight_kg=40.0))
            session.add(WeightLog(animal_id=animal_id, recorded_on=date(2025, 1, 11), weight_kg=35.0))
            session.commit()

            entries = animal_service.weight_history(session, animal_id)

        assert entries[1].adg == pytest.approx(-0.5)

    def test_empty_history(self, db, animal_factory):
        animal_id = animal_factory()

        with TestingSessionLocal() as session:
            assert animal_service.weight_history(session, animal_id) == []

    def test_the_detail_page_reports_adg_in_grams(self, farmer_client, animal_factory):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, weight_kg="30.0", recorded_on="2025-01-01")
        log_weight(farmer_client, animal_id, weight_kg="40.0", recorded_on="2025-01-21")

        response = farmer_client.get(f"/animals/{animal_id}")

        assert "500 g/day" in response.text

    def test_one_weighing_shows_the_baseline_hint(self, farmer_client, animal_factory):
        animal_id = animal_factory()

        log_weight(farmer_client, animal_id, weight_kg="30.0")

        response = farmer_client.get(f"/animals/{animal_id}")

        assert "Need 2 weighings" in response.text


class TestHerdCounts:
    def test_counts_by_status(self, db, animal_factory):
        animal_factory(tag_number="PIG-001", status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="PIG-002", status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="PIG-003", status=AnimalStatus.SOLD)

        counts = animal_service.count_by_status(db)

        assert counts[AnimalStatus.ACTIVE] == 2
        assert counts[AnimalStatus.SOLD] == 1
        assert counts[AnimalStatus.CULLED] == 0

    def test_active_count_ignores_sold_animals(self, db, animal_factory):
        animal_factory(tag_number="PIG-001", status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="PIG-002", status=AnimalStatus.SOLD)
        animal_factory(tag_number="PIG-003", status=AnimalStatus.DECEASED)

        assert animal_service.active_count(db) == 1

    def test_average_weight_of_the_active_herd(self, db, animal_factory):
        animal_factory(tag_number="PIG-001", status=AnimalStatus.ACTIVE, current_weight=40.0)
        animal_factory(tag_number="PIG-002", status=AnimalStatus.ACTIVE, current_weight=60.0)
        animal_factory(tag_number="PIG-003", status=AnimalStatus.SOLD, current_weight=999.0)

        assert animal_service.average_current_weight(db) == pytest.approx(50.0)

    def test_average_weight_is_none_when_nothing_is_weighed(self, db, animal_factory):
        animal_factory(current_weight=None)

        assert animal_service.average_current_weight(db) is None


# --------------------------------------------------------------------------
# deletion
# --------------------------------------------------------------------------


class TestDeleteAnimal:
    def test_deletes_an_animal(self, farmer_client, animal_factory):
        animal_id = animal_factory()

        response = farmer_client.post(f"/animals/delete/{animal_id}", follow_redirects=False)

        assert response.status_code == 303
        assert count_animals() == 0

    def test_deletes_its_weight_logs(self, farmer_client, animal_factory, db):
        animal_id = animal_factory()
        log_weight(farmer_client, animal_id, weight_kg="40.0")

        farmer_client.post(f"/animals/delete/{animal_id}", follow_redirects=False)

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

        response = farmer_client.post(f"/animals/delete/{animal_id}", follow_redirects=False)

        assert response.status_code == 303
        assert count_animals() == 1
        assert "financial records" in farmer_client.get("/animals/").text

    def test_refuses_when_revenue_references_it(
        self, farmer_client, animal_factory, revenue_factory
    ):
        animal_id = animal_factory()
        revenue_factory("45000.00", animal_id=animal_id)

        farmer_client.post(f"/animals/delete/{animal_id}", follow_redirects=False)

        assert count_animals() == 1

    def test_deleting_an_unknown_id_is_harmless(self, farmer_client):
        response = farmer_client.post("/animals/delete/99999", follow_redirects=False)

        assert response.status_code == 303

    def test_requires_authentication(self, client, animal_factory):
        animal_id = animal_factory()

        client.post(f"/animals/delete/{animal_id}", follow_redirects=False)

        assert count_animals() == 1
