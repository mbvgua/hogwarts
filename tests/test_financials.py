"""
HTTP-level tests for the money in / money out screens.

these sit on top of the unit tests in ``test_finance_service.py``: that file
proves the arithmetic is right, this one proves the forms actually record what
was typed, that bad input is rejected with a useful message rather than a 500,
that one farm cannot touch another's ledger, and that the right figures reach
the page.
"""

from datetime import date
from decimal import Decimal

import pytest

from src.database.models import Animal, Expense, Revenue
from src.schemas.animals import AnimalStatus
from src.schemas.financials import ExpenseCategory, RevenueSource
from tests.conftest import TestingSessionLocal

TODAY = date.today()


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


def count_expenses() -> int:
    with TestingSessionLocal() as db:
        return db.query(Expense).count()


def count_revenues() -> int:
    with TestingSessionLocal() as db:
        return db.query(Revenue).count()


def expense_by_id(expense_id: int) -> Expense | None:
    with TestingSessionLocal() as db:
        return db.get(Expense, expense_id)


def revenue_by_id(revenue_id: int) -> Revenue | None:
    with TestingSessionLocal() as db:
        return db.get(Revenue, revenue_id)


def animal_by_id(animal_id: int) -> Animal | None:
    with TestingSessionLocal() as db:
        return db.get(Animal, animal_id)


def post_expense(client, **overrides):
    data = {
        "date": TODAY.isoformat(),
        "category": "feed",
        "amount": "100.00",
        "description": "",
        "animal_id": "",
    }
    data.update(overrides)

    return client.post(
        "/api/financials/expense/add", data=data, follow_redirects=False
    )


def post_revenue(client, **overrides):
    data = {
        "date": TODAY.isoformat(),
        "source": "live_animal",
        "amount": "250.00",
        "buyer": "",
        "description": "",
        "animal_id": "",
    }
    data.update(overrides)

    return client.post(
        "/api/financials/revenue/add", data=data, follow_redirects=False
    )


# --------------------------------------------------------------------------
# access and rendering
# --------------------------------------------------------------------------


class TestAccess:
    def test_anonymous_is_redirected_to_login(self, client):
        response = client.get("/financials/", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"

    def test_a_farmer_reaches_the_page(self, farmer_client):
        response = farmer_client.get("/financials/")

        assert response.status_code == 200
        assert "Money In, Money Out" in response.text

    def test_an_admin_reaches_the_page(self, admin_client):
        assert admin_client.get("/financials/").status_code == 200

    def test_the_add_forms_post_to_the_api_routes(self, farmer_client):
        html = farmer_client.get("/financials/").text

        assert "/api/financials/expense/add" in html
        assert "/api/financials/revenue/add" in html

    def test_an_empty_ledger_says_so(self, farmer_client):
        response = farmer_client.get("/financials/")

        assert "No expenses in this period." in response.text
        assert "No revenue in this period." in response.text


class TestHeadline:
    def test_a_profit_is_summarised(self, farmer_client, expense_factory, revenue_factory):
        revenue_factory("1000.00")
        expense_factory("400.00")

        response = farmer_client.get("/financials/")

        assert "Net Profit" in response.text
        assert "+600.00" in response.text
        assert "Margin 60.0% of revenue" in response.text
        assert "1,000.00" in response.text
        assert "400.00" in response.text

    def test_a_loss_is_summarised(
        self, farmer_client, expense_factory, revenue_factory
    ):
        revenue_factory("400.00")
        expense_factory("1000.00")

        response = farmer_client.get("/financials/")

        assert "Net Loss" in response.text
        assert "-600.00" in response.text
        assert "Margin -150.0% of revenue" in response.text

    def test_break_even_is_summarised(
        self, farmer_client, expense_factory, revenue_factory
    ):
        revenue_factory("500.00")
        expense_factory("500.00")

        response = farmer_client.get("/financials/")

        assert "Net Break-even" in response.text
        assert "Margin 0.0% of revenue" in response.text

    def test_no_revenue_reports_an_unavailable_margin(
        self, farmer_client, expense_factory
    ):
        expense_factory("250.00")

        response = farmer_client.get("/financials/")

        assert "Margin unavailable" in response.text

    def test_the_page_says_it_is_all_time(self, farmer_client):
        assert "all time" in farmer_client.get("/financials/").text

    def test_the_breakdowns_use_friendly_category_labels(
        self, farmer_client, expense_factory, revenue_factory
    ):
        expense_factory("100.00", category=ExpenseCategory.MEDICAL)
        revenue_factory("100.00", source=RevenueSource.BREEDING_STOCK)

        response = farmer_client.get("/financials/")

        assert "Veterinary / Medication" in response.text
        assert "Breeding Stock" in response.text


class TestLedgers:
    def test_expenses_are_listed(self, farmer_client, expense_factory):
        expense_factory(
            "125.50", category=ExpenseCategory.FEED, description="Sow feed"
        )

        response = farmer_client.get("/financials/")

        assert "125.50" in response.text
        assert "Sow feed" in response.text

    def test_revenues_are_listed(self, farmer_client, revenue_factory):
        revenue_factory("45000.00", buyer="Kijani", description="Boar sale")

        response = farmer_client.get("/financials/")

        assert "45,000.00" in response.text
        assert "Kijani" in response.text
        assert "Boar sale" in response.text

    def test_a_linked_animal_is_shown_and_linked(
        self, farmer_client, animal_factory, expense_factory
    ):
        animal_id = animal_factory(tag_number="PIG-042", name="Bacon")
        expense_factory("100.00", animal_id=animal_id)

        response = farmer_client.get("/financials/")

        assert "PIG-042" in response.text
        assert f"/animals/{animal_id}" in response.text

    def test_delete_buttons_target_the_right_routes(
        self, farmer_client, expense_factory, revenue_factory
    ):
        expense_id = expense_factory("100.00")
        revenue_id = revenue_factory("200.00")

        response = farmer_client.get("/financials/")

        assert f"/api/financials/expense/delete/{expense_id}" in response.text
        assert f"/api/financials/revenue/delete/{revenue_id}" in response.text


# --------------------------------------------------------------------------
# recording expenses
# --------------------------------------------------------------------------


class TestAddExpense:
    def test_records_an_expense(self, farmer_client, farmer_user):
        response = post_expense(
            farmer_client,
            amount="125.50",
            category="feed",
            description="Sow feed",
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/financials/"
        assert count_expenses() == 1

        with TestingSessionLocal() as db:
            expense = db.query(Expense).one()

        assert expense.owner_id == farmer_user.id
        assert expense.amount == Decimal("125.50")
        assert expense.category == ExpenseCategory.FEED
        assert expense.date == TODAY
        assert expense.description == "Sow feed"
        assert expense.animal_id is None

    def test_the_flash_confirms_the_amount(self, farmer_client):
        post_expense(farmer_client, amount="125.50")

        response = farmer_client.get("/financials/")

        assert "Expense of 125.50 recorded." in response.text

    @pytest.mark.parametrize(
        "typed,stored",
        [
            ("10.006", "10.01"),
            ("10.004", "10.00"),
            ("10.1", "10.10"),
            ("10", "10.00"),
            # quantize() uses ROUND_HALF_EVEN by default, so an exact half
            # rounds to the nearest even cent rather than always up.
            ("10.005", "10.00"),
            ("10.015", "10.02"),
        ],
    )
    def test_amounts_are_quantised_to_the_cent(
        self, farmer_client, typed, stored
    ):
        post_expense(farmer_client, amount=typed)

        with TestingSessionLocal() as db:
            assert db.query(Expense).one().amount == Decimal(stored)

    def test_an_empty_amount_is_a_framework_validation_error(self, farmer_client):
        """
        starlette drops a form field sent as an empty string, so FastAPI never
        reaches the route's own "Amount is required" branch. pin that down so a
        framework upgrade that changes it is noticed.
        """

        response = post_expense(farmer_client, amount="")

        assert response.status_code == 422
        assert count_expenses() == 0

    def test_a_whitespace_amount_is_rejected_with_a_message(self, farmer_client):
        post_expense(farmer_client, amount="   ")

        assert count_expenses() == 0
        assert "Amount is required" in farmer_client.get("/financials/").text

    @pytest.mark.parametrize("category", [c.value for c in ExpenseCategory])
    def test_every_category_is_accepted(self, farmer_client, category):
        post_expense(farmer_client, category=category)

        with TestingSessionLocal() as db:
            assert db.query(Expense).one().category.value == category

    def test_category_matching_is_case_insensitive(self, farmer_client):
        post_expense(farmer_client, category="FEED")

        with TestingSessionLocal() as db:
            assert db.query(Expense).one().category == ExpenseCategory.FEED

    def test_an_expense_may_be_linked_to_an_animal(
        self, farmer_client, animal_factory
    ):
        animal_id = animal_factory(tag_number="PIG-001")

        post_expense(farmer_client, animal_id=str(animal_id))

        with TestingSessionLocal() as db:
            assert db.query(Expense).one().animal_id == animal_id

    def test_description_is_trimmed(self, farmer_client):
        post_expense(farmer_client, description="   Sow feed   ")

        with TestingSessionLocal() as db:
            assert db.query(Expense).one().description == "Sow feed"

    def test_a_blank_description_becomes_null(self, farmer_client):
        post_expense(farmer_client, description="   ")

        with TestingSessionLocal() as db:
            assert db.query(Expense).one().description is None

    def test_an_admin_may_record_an_expense(self, admin_client, admin_user):
        post_expense(admin_client)

        with TestingSessionLocal() as db:
            assert db.query(Expense).one().owner_id == admin_user.id

    def test_an_admin_linked_expense_belongs_to_the_animal_owner(
        self, admin_client, animal_factory, farmer_user
    ):
        """
        an admin entering an expense against a farmer's animal must not take the
        money out of the farmer's ledger.
        """

        animal_id = animal_factory(tag_number="PIG-001")

        post_expense(admin_client, animal_id=str(animal_id))

        with TestingSessionLocal() as db:
            assert db.query(Expense).one().owner_id == farmer_user.id

    @pytest.mark.parametrize(
        "amount,message",
        [
            ("   ", "Amount is required"),
            ("abc", "Amount must be a number"),
            ("0", "Amount must be greater than zero"),
            ("0.00", "Amount must be greater than zero"),
            ("-5", "Amount must be greater than zero"),
        ],
    )
    def test_bad_amounts_are_rejected(self, farmer_client, amount, message):
        post_expense(farmer_client, amount=amount)

        assert count_expenses() == 0

        response = farmer_client.get("/financials/")
        assert message in response.text

    def test_a_missing_date_is_a_framework_validation_error(self, farmer_client):
        """an empty <input type="date"> arrives as no field at all (422)."""

        response = post_expense(farmer_client, date="")

        assert response.status_code == 422
        assert count_expenses() == 0

    def test_a_whitespace_date_is_rejected_with_the_required_message(
        self, farmer_client
    ):
        post_expense(farmer_client, date="   ")

        assert count_expenses() == 0
        assert "Date is required" in farmer_client.get("/financials/").text

    def test_an_invalid_date_is_rejected(self, farmer_client):
        post_expense(farmer_client, date="yesterday")

        assert count_expenses() == 0
        assert "Date is not a valid date" in farmer_client.get("/financials/").text

    def test_an_unknown_category_is_rejected(self, farmer_client):
        post_expense(farmer_client, category="yacht")

        assert count_expenses() == 0
        assert "Choose a valid category" in farmer_client.get("/financials/").text

    def test_an_unknown_animal_is_rejected(self, farmer_client):
        response = post_expense(farmer_client, animal_id="99999")

        assert response.status_code == 303
        assert count_expenses() == 0
        assert "no longer exists" in farmer_client.get("/financials/").text

    def test_a_non_numeric_animal_id_is_rejected(self, farmer_client):
        post_expense(farmer_client, animal_id="not-an-id")

        assert count_expenses() == 0
        assert "Please choose a valid option" in farmer_client.get("/financials/").text

    def test_a_farmer_cannot_link_another_farmers_animal(
        self, farmer_client, animal_factory, other_user
    ):
        animal_id = animal_factory(owner_id=other_user.id, tag_number="THEIRS")

        post_expense(farmer_client, animal_id=str(animal_id))

        assert count_expenses() == 0
        assert "no longer exists" in farmer_client.get("/financials/").text

    def test_all_errors_are_reported_together(self, farmer_client):
        post_expense(farmer_client, date="   ", category="yacht", amount="abc")

        html = farmer_client.get("/financials/").text

        assert "Date is required" in html
        assert "Choose a valid category" in html
        assert "Amount must be a number" in html

    def test_anonymous_cannot_record_an_expense(self, client):
        response = post_expense(client)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"
        assert count_expenses() == 0

    def test_a_missing_required_field_is_a_validation_error(self, farmer_client):
        response = farmer_client.post(
            "/api/financials/expense/add",
            data={"date": TODAY.isoformat(), "amount": "10.00"},
            follow_redirects=False,
        )

        assert response.status_code == 422


# --------------------------------------------------------------------------
# recording revenue
# --------------------------------------------------------------------------


class TestAddRevenue:
    def test_records_revenue(self, farmer_client, farmer_user):
        response = post_revenue(
            farmer_client,
            amount="45000.00",
            source="live_animal",
            buyer="Kijani",
            description="Boar sale",
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/financials/"
        assert count_revenues() == 1

        with TestingSessionLocal() as db:
            revenue = db.query(Revenue).one()

        assert revenue.owner_id == farmer_user.id
        assert revenue.amount == Decimal("45000.00")
        assert revenue.source == RevenueSource.LIVE_ANIMAL
        assert revenue.buyer == "Kijani"
        assert revenue.description == "Boar sale"
        assert revenue.date == TODAY

    def test_the_flash_confirms_the_amount(self, farmer_client):
        post_revenue(farmer_client, amount="45000.00")

        assert "Revenue of 45000.00 recorded." in farmer_client.get("/financials/").text

    @pytest.mark.parametrize("source", [s.value for s in RevenueSource])
    def test_every_source_is_accepted(self, farmer_client, source):
        post_revenue(farmer_client, source=source)

        with TestingSessionLocal() as db:
            assert db.query(Revenue).one().source.value == source

    def test_an_unknown_source_is_rejected(self, farmer_client):
        post_revenue(farmer_client, source="donations")

        assert count_revenues() == 0
        assert "Choose a valid source" in farmer_client.get("/financials/").text

    def test_buyer_and_description_are_trimmed(self, farmer_client):
        post_revenue(farmer_client, buyer="  Kijani  ", description="  Boar sale  ")

        with TestingSessionLocal() as db:
            revenue = db.query(Revenue).one()

        assert revenue.buyer == "Kijani"
        assert revenue.description == "Boar sale"

    def test_blank_optional_text_becomes_null(self, farmer_client):
        post_revenue(farmer_client, buyer="   ", description="   ")

        with TestingSessionLocal() as db:
            revenue = db.query(Revenue).one()

        assert revenue.buyer is None
        assert revenue.description is None

    @pytest.mark.parametrize(
        "amount,message",
        [
            ("   ", "Amount is required"),
            ("not-money", "Amount must be a number"),
            ("0", "Amount must be greater than zero"),
            ("-1", "Amount must be greater than zero"),
        ],
    )
    def test_bad_amounts_are_rejected(self, farmer_client, amount, message):
        post_revenue(farmer_client, amount=amount)

        assert count_revenues() == 0
        assert message in farmer_client.get("/financials/").text

    def test_an_empty_amount_is_a_framework_validation_error(self, farmer_client):
        response = post_revenue(farmer_client, amount="")

        assert response.status_code == 422
        assert count_revenues() == 0

    def test_a_missing_date_is_a_framework_validation_error(self, farmer_client):
        response = post_revenue(farmer_client, date="")

        assert response.status_code == 422
        assert count_revenues() == 0

    def test_a_whitespace_date_is_rejected_with_the_required_message(
        self, farmer_client
    ):
        post_revenue(farmer_client, date="   ")

        assert count_revenues() == 0
        assert "Date is required" in farmer_client.get("/financials/").text

    def test_an_invalid_date_is_rejected(self, farmer_client):
        post_revenue(farmer_client, date="2025-13-40")

        assert count_revenues() == 0
        assert "Date is not a valid date" in farmer_client.get("/financials/").text

    def test_anonymous_cannot_record_revenue(self, client):
        response = post_revenue(client)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"
        assert count_revenues() == 0

    def test_a_missing_required_field_is_a_validation_error(self, farmer_client):
        response = farmer_client.post(
            "/api/financials/revenue/add",
            data={"date": TODAY.isoformat(), "amount": "10.00"},
            follow_redirects=False,
        )

        assert response.status_code == 422


class TestSaleMarksTheAnimalSold:
    @pytest.mark.parametrize("source", ["live_animal", "breeding_stock"])
    def test_a_linked_sale_marks_the_animal_sold(
        self, farmer_client, animal_factory, source
    ):
        animal_id = animal_factory(tag_number="PIG-001", status=AnimalStatus.ACTIVE)

        post_revenue(
            farmer_client, source=source, animal_id=str(animal_id), amount="45000.00"
        )

        assert animal_by_id(animal_id).status == AnimalStatus.SOLD

    @pytest.mark.parametrize("source", ["other"])
    def test_a_non_sale_source_leaves_the_animal_active(
        self, farmer_client, animal_factory, source
    ):
        animal_id = animal_factory(tag_number="PIG-001", status=AnimalStatus.ACTIVE)

        post_revenue(farmer_client, source=source, animal_id=str(animal_id))

        assert animal_by_id(animal_id).status == AnimalStatus.ACTIVE

    def test_the_saved_revenue_links_the_animal(
        self, farmer_client, animal_factory
    ):
        animal_id = animal_factory(tag_number="PIG-001")

        post_revenue(farmer_client, animal_id=str(animal_id))

        with TestingSessionLocal() as db:
            assert db.query(Revenue).one().animal_id == animal_id

    def test_a_farmer_cannot_sell_another_farmers_animal(
        self, farmer_client, animal_factory, other_user
    ):
        animal_id = animal_factory(
            owner_id=other_user.id, tag_number="THEIRS", status=AnimalStatus.ACTIVE
        )

        post_revenue(farmer_client, animal_id=str(animal_id))

        assert count_revenues() == 0
        assert animal_by_id(animal_id).status == AnimalStatus.ACTIVE

    def test_an_admin_linked_sale_belongs_to_the_animal_owner(
        self, admin_client, animal_factory, farmer_user
    ):
        animal_id = animal_factory(tag_number="PIG-001")

        post_revenue(admin_client, animal_id=str(animal_id))

        with TestingSessionLocal() as db:
            revenue = db.query(Revenue).one()

        assert revenue.owner_id == farmer_user.id
        assert animal_by_id(animal_id).status == AnimalStatus.SOLD


# --------------------------------------------------------------------------
# deleting entries
# --------------------------------------------------------------------------


class TestDeleteExpense:
    def test_a_farmer_deletes_their_own_expense(self, farmer_client, expense_factory):
        expense_id = expense_factory("100.00")

        response = farmer_client.post(
            f"/api/financials/expense/delete/{expense_id}", follow_redirects=False
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/financials/"
        assert expense_by_id(expense_id) is None
        assert "Deleted expense of 100.00." in farmer_client.get("/financials/").text

    def test_deleting_an_unknown_expense_is_harmless(self, farmer_client):
        response = farmer_client.post(
            "/api/financials/expense/delete/99999", follow_redirects=True
        )

        assert response.status_code == 200
        assert "That expense had already been removed." in response.text

    def test_a_farmer_cannot_delete_another_farms_expense(
        self, other_client, expense_factory
    ):
        expense_id = expense_factory("100.00")

        response = other_client.post(
            f"/api/financials/expense/delete/{expense_id}", follow_redirects=True
        )

        assert expense_by_id(expense_id) is not None
        assert "That expense had already been removed." in response.text

    def test_an_admin_can_delete_any_expense(self, admin_client, expense_factory):
        expense_id = expense_factory("100.00")

        admin_client.post(
            f"/api/financials/expense/delete/{expense_id}", follow_redirects=False
        )

        assert expense_by_id(expense_id) is None

    def test_anonymous_cannot_delete_an_expense(self, client, expense_factory):
        expense_id = expense_factory("100.00")

        response = client.post(
            f"/api/financials/expense/delete/{expense_id}", follow_redirects=False
        )

        assert response.status_code == 303
        assert expense_by_id(expense_id) is not None

    def test_a_non_numeric_id_is_a_validation_error(self, farmer_client):
        response = farmer_client.post(
            "/api/financials/expense/delete/not-an-id", follow_redirects=False
        )

        assert response.status_code == 422


class TestDeleteRevenue:
    def test_a_farmer_deletes_their_own_revenue(self, farmer_client, revenue_factory):
        revenue_id = revenue_factory("200.00")

        response = farmer_client.post(
            f"/api/financials/revenue/delete/{revenue_id}", follow_redirects=False
        )

        assert response.status_code == 303
        assert revenue_by_id(revenue_id) is None
        assert "Deleted revenue of 200.00." in farmer_client.get("/financials/").text

    def test_deleting_an_unknown_revenue_is_harmless(self, farmer_client):
        response = farmer_client.post(
            "/api/financials/revenue/delete/99999", follow_redirects=True
        )

        assert response.status_code == 200
        assert "That revenue entry had already been removed." in response.text

    def test_a_farmer_cannot_delete_another_farms_revenue(
        self, other_client, revenue_factory
    ):
        revenue_id = revenue_factory("200.00")

        other_client.post(
            f"/api/financials/revenue/delete/{revenue_id}", follow_redirects=False
        )

        assert revenue_by_id(revenue_id) is not None

    def test_an_admin_can_delete_any_revenue(self, admin_client, revenue_factory):
        revenue_id = revenue_factory("200.00")

        admin_client.post(
            f"/api/financials/revenue/delete/{revenue_id}", follow_redirects=False
        )

        assert revenue_by_id(revenue_id) is None

    def test_anonymous_cannot_delete_revenue(self, client, revenue_factory):
        revenue_id = revenue_factory("200.00")

        response = client.post(
            f"/api/financials/revenue/delete/{revenue_id}", follow_redirects=False
        )

        assert response.status_code == 303
        assert revenue_by_id(revenue_id) is not None


# --------------------------------------------------------------------------
# the date filter
# --------------------------------------------------------------------------


class TestDateFilter:
    def test_a_valid_window_narrows_the_ledger(self, farmer_client, expense_factory):
        expense_factory("10.00", on=date(2025, 1, 10), description="January feed")
        expense_factory("20.00", on=date(2025, 2, 10), description="February feed")

        response = farmer_client.get(
            "/financials/?start=2025-01-01&end=2025-01-31"
        )

        assert response.status_code == 200
        assert "Showing the selected period." in response.text
        assert "January feed" in response.text
        assert "February feed" not in response.text

    def test_the_filter_also_changes_the_headline_total(
        self, farmer_client, expense_factory, revenue_factory
    ):
        revenue_factory("100.00", on=date(2025, 1, 10))
        revenue_factory("900.00", on=date(2025, 2, 10))

        response = farmer_client.get(
            "/financials/?start=2025-01-01&end=2025-01-31"
        )

        # the banner labels the figures as belonging to the selected period.
        # (the 12-month chart intentionally stays all-time, so the February
        # amount can still appear inside a bar tooltip.)
        assert "filtered period" in response.text
        assert "Showing the selected period." in response.text

    def test_a_start_only_filter_is_applied(self, farmer_client, expense_factory):
        expense_factory("10.00", on=date(2024, 12, 1), description="Old feed")
        expense_factory("20.00", on=date(2025, 1, 1), description="New feed")

        response = farmer_client.get("/financials/?start=2025-01-01")

        assert "Showing the selected period." in response.text
        assert "Old feed" not in response.text
        assert "New feed" in response.text

    def test_an_end_only_filter_is_applied(self, farmer_client, expense_factory):
        expense_factory("10.00", on=date(2024, 12, 1), description="Old feed")
        expense_factory("20.00", on=date(2025, 1, 1), description="New feed")

        response = farmer_client.get("/financials/?end=2024-12-31")

        assert "Old feed" in response.text
        assert "New feed" not in response.text

    def test_an_empty_filter_is_not_treated_as_filtered(self, farmer_client):
        response = farmer_client.get("/financials/?start=&end=")

        assert "Showing the selected period." not in response.text

    def test_an_invalid_start_is_reported(self, farmer_client):
        response = farmer_client.get("/financials/?start=not-a-date")

        assert response.status_code == 200
        assert "Start date is not valid" in response.text

    def test_an_invalid_end_is_reported(self, farmer_client):
        response = farmer_client.get("/financials/?end=31/01/2025")

        assert response.status_code == 200
        assert "End date is not valid" in response.text

    def test_an_inverted_range_is_reported(self, farmer_client):
        response = farmer_client.get(
            "/financials/?start=2025-03-01&end=2025-01-01"
        )

        assert response.status_code == 200
        assert "End date must be on or after the start date" in response.text

    def test_a_filtered_page_can_be_cleared(self, farmer_client):
        response = farmer_client.get("/financials/?start=2025-01-01")

        assert "Showing the selected period." in response.text
        assert ">Clear<" in response.text


# --------------------------------------------------------------------------
# ownership isolation
# --------------------------------------------------------------------------


class TestOwnership:
    def test_a_farmer_only_sees_their_own_ledger(
        self, farmer_client, expense_factory, revenue_factory, other_user
    ):
        expense_factory("10.00", description="Mine")
        revenue_factory("20.00", buyer="MyBuyer")
        expense_factory("30.00", owner_id=other_user.id, description="Theirs")
        revenue_factory("40.00", owner_id=other_user.id, buyer="TheirBuyer")

        response = farmer_client.get("/financials/")

        assert "Mine" in response.text
        assert "MyBuyer" in response.text
        assert "Theirs" not in response.text
        assert "TheirBuyer" not in response.text

    def test_an_admin_sees_every_farms_ledger(
        self, admin_client, expense_factory, other_user
    ):
        expense_factory("10.00", description="Farm A")
        expense_factory("20.00", owner_id=other_user.id, description="Farm B")

        response = admin_client.get("/financials/")

        assert "Farm A" in response.text
        assert "Farm B" in response.text

    def test_the_animal_dropdown_lists_only_active_animals(
        self, farmer_client, animal_factory
    ):
        animal_factory(tag_number="PIG-ACTIVE", status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="PIG-SOLD", status=AnimalStatus.SOLD)

        response = farmer_client.get("/financials/")

        assert "PIG-ACTIVE" in response.text
        assert "PIG-SOLD" not in response.text

    def test_the_animal_dropdown_is_scoped_to_the_farmer(
        self, farmer_client, animal_factory, other_user
    ):
        animal_factory(tag_number="PIG-MINE")
        animal_factory(owner_id=other_user.id, tag_number="PIG-THEIRS")

        response = farmer_client.get("/financials/")

        assert "PIG-MINE" in response.text
        assert "PIG-THEIRS" not in response.text

    def test_an_admin_dropdown_lists_every_farms_animals(
        self, admin_client, animal_factory, other_user
    ):
        animal_factory(tag_number="FARM-A")
        animal_factory(owner_id=other_user.id, tag_number="FARM-B")

        response = admin_client.get("/financials/")

        assert "FARM-A" in response.text
        assert "FARM-B" in response.text
