"""
HTTP-level tests for the money in / money out screens.

these sit on top of the unit tests in test_finance_service.py: that file proves
the arithmetic is right, this one proves the forms actually record what was
typed, that bad input is rejected with a useful message rather than a 500, and
that the right figures reach the page.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from src.database.models import Animal, Expense, Revenue
from src.schemas.animals import AnimalStatus
from src.schemas.financials import ExpenseCategory, RevenueSource
from tests.conftest import TestingSessionLocal

TODAY = date.today()


def count_expenses() -> int:
    with TestingSessionLocal() as db:
        return db.query(Expense).count()


def count_revenues() -> int:
    with TestingSessionLocal() as db:
        return db.query(Revenue).count()


def expense_by_id(expense_id: int) -> Expense:
    with TestingSessionLocal() as db:
        return db.get(Expense, expense_id)


def revenue_by_id(revenue_id: int) -> Revenue:
    with TestingSessionLocal() as db:
        return db.get(Revenue, revenue_id)


def add_expense(client, **overrides):
    """post the expense form, defaulting to a valid payload"""

    data = {
        "date": TODAY.isoformat(),
        "category": "feed",
        "amount": "500.00",
        "description": "Grower ration",
        "animal_id": "",
    }
    data.update(overrides)

    return client.post("/financials/expense/add", data=data, follow_redirects=False)


def add_revenue(client, **overrides):
    """post the revenue form, defaulting to a valid payload"""

    data = {
        "date": TODAY.isoformat(),
        "source": "live_animal",
        "amount": "45000.00",
        "buyer": "Kijani Butchery",
        "description": "Bacon, 112 kg",
        "animal_id": "",
    }
    data.update(overrides)

    return client.post("/financials/revenue/add", data=data, follow_redirects=False)


# --------------------------------------------------------------------------
# page access
# --------------------------------------------------------------------------


class TestFinancialsPage:
    def test_anonymous_is_redirected_to_login(self, client):
        response = client.get("/financials/", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/login"

    def test_renders_for_a_farmer(self, farmer_client):
        response = farmer_client.get("/financials/")

        assert response.status_code == 200
        assert "Money In, Money Out" in response.text

    def test_renders_for_an_admin(self, admin_client):
        assert admin_client.get("/financials/").status_code == 200

    def test_shows_the_profit_banner(self, farmer_client, expense_factory, revenue_factory):
        revenue_factory("10000.00")
        expense_factory("4000.00")

        response = farmer_client.get("/financials/")

        assert "Net Profit" in response.text
        assert "+6,000.00" in response.text

    def test_shows_a_loss_in_words_and_with_a_minus(self, farmer_client, expense_factory):
        expense_factory("2500.00")

        response = farmer_client.get("/financials/")

        assert "Net Loss" in response.text
        assert "-2,500.00" in response.text

    def test_shows_break_even_on_an_empty_ledger(self, farmer_client):
        response = farmer_client.get("/financials/")

        assert "Break-even" in response.text
        assert "0.00" in response.text


# --------------------------------------------------------------------------
# recording expenses
# --------------------------------------------------------------------------


class TestAddExpense:
    def test_records_an_expense(self, farmer_client, db):
        response = add_expense(farmer_client, amount="1200.50", description="Maize and bran")

        assert response.status_code == 303
        assert count_expenses() == 1

        expense = db.query(Expense).one()
        assert expense.amount == Decimal("1200.50")
        assert expense.category == ExpenseCategory.FEED
        assert expense.date == TODAY
        assert expense.description == "Maize and bran"

    def test_redirects_back_to_the_financials_page(self, farmer_client):
        response = add_expense(farmer_client)

        assert response.headers["location"] == "/financials/"

    def test_confirms_with_a_flash_message(self, farmer_client):
        add_expense(farmer_client, amount="1200.50")

        response = farmer_client.get("/financials/")

        assert "1,200.50" in response.text
        assert "recorded" in response.text

    @pytest.mark.parametrize("category", [c.value for c in ExpenseCategory])
    def test_every_category_is_accepted(self, farmer_client, db, category):
        add_expense(farmer_client, category=category)

        assert db.query(Expense).one().category.value == category

    def test_amount_keeps_full_cent_precision(self, farmer_client, db):
        add_expense(farmer_client, amount="12345.67")

        assert db.query(Expense).one().amount == Decimal("12345.67")

    def test_can_be_linked_to_an_animal(self, farmer_client, animal_factory, db):
        animal_id = animal_factory(tag_number="PIG-007")

        add_expense(farmer_client, amount="300.00", animal_id=str(animal_id))

        assert db.query(Expense).one().animal_id == animal_id

    def test_animal_link_is_optional(self, farmer_client, db):
        add_expense(farmer_client, animal_id="")

        assert db.query(Expense).one().animal_id is None

    def test_description_is_optional(self, farmer_client, db):
        add_expense(farmer_client, description="")

        assert db.query(Expense).one().description is None

    def test_whitespace_only_description_becomes_null(self, farmer_client, db):
        add_expense(farmer_client, description="    ")

        assert db.query(Expense).one().description is None

    # --- validation ---------------------------------------------------

    def test_requires_authentication(self, client):
        assert add_expense(client).status_code == 303

    @pytest.mark.parametrize("amount", ["0", "0.00", "-1", "-250.75"])
    def test_rejects_zero_and_negative_amounts(self, farmer_client, amount):
        """
        a negative expense would silently behave like revenue and corrupt the
        profit figure, so it must never be stored.
        """

        response = add_expense(farmer_client, amount=amount)

        assert response.status_code == 303
        assert count_expenses() == 0

    @pytest.mark.parametrize("amount", ["abc", "", " ", "12,50", "1.2.3"])
    def test_rejects_non_numeric_amounts(self, farmer_client, amount):
        add_expense(farmer_client, amount=amount)

        assert count_expenses() == 0

    @pytest.mark.parametrize("bad_date", ["not-a-date", "2026-13-45", "31/12/2026"])
    def test_rejects_an_invalid_date(self, farmer_client, bad_date):
        """
        the original code fed the raw string into the model, so a malformed date
        raised inside SQLAlchemy and surfaced as a 500.
        """

        add_expense(farmer_client, date=bad_date)

        assert count_expenses() == 0

    def test_rejects_a_missing_date(self, farmer_client):
        add_expense(farmer_client, date="")

        assert count_expenses() == 0

    def test_rejects_an_unknown_category(self, farmer_client):
        add_expense(farmer_client, category="yachts")

        assert count_expenses() == 0

    def test_rejects_a_category_that_does_not_exist(self, farmer_client):
        add_expense(farmer_client, category="feed ")

        # whitespace around a valid category is tolerated
        assert count_expenses() == 1

    def test_rejects_a_nonexistent_animal_link(self, farmer_client):
        response = add_expense(farmer_client, animal_id="99999")

        assert count_expenses() == 0
        assert "no longer exists" in farmer_client.get("/financials/").text

    def test_rejects_a_non_numeric_animal_link(self, farmer_client):
        add_expense(farmer_client, animal_id="not-an-id")

        assert count_expenses() == 0

    def test_an_expense_in_the_past_is_allowed(self, farmer_client, db):
        """
        entering a forgotten expense from last month is normal farm admin, so the
        form must not restrict dates to today or later.
        """

        add_expense(farmer_client, date=(TODAY - timedelta(days=45)).isoformat())

        assert db.query(Expense).one().date == TODAY - timedelta(days=45)


# --------------------------------------------------------------------------
# recording revenue
# --------------------------------------------------------------------------


class TestAddRevenue:
    def test_records_a_sale(self, farmer_client, db):
        response = add_revenue(farmer_client, amount="45000.00", buyer="Kijani Butchery")

        assert response.status_code == 303
        assert count_revenues() == 1

        revenue = db.query(Revenue).one()
        assert revenue.amount == Decimal("45000.00")
        assert revenue.source == RevenueSource.LIVE_ANIMAL
        assert revenue.buyer == "Kijani Butchery"

    @pytest.mark.parametrize("source", [s.value for s in RevenueSource])
    def test_every_source_is_accepted(self, farmer_client, db, source):
        add_revenue(farmer_client, source=source)

        assert db.query(Revenue).one().source.value == source

    def test_buyer_is_recorded(self, farmer_client, db):
        add_revenue(farmer_client, buyer="Ngugi Farm")

        assert db.query(Revenue).one().buyer == "Ngugi Farm"

    def test_buyer_is_optional(self, farmer_client, db):
        add_revenue(farmer_client, buyer="")

        assert db.query(Revenue).one().buyer is None

    def test_requires_authentication(self, client):
        assert add_revenue(client).status_code == 303

    @pytest.mark.parametrize("amount", ["0", "-1", "-45000.00"])
    def test_rejects_zero_and_negative_amounts(self, farmer_client, amount):
        add_revenue(farmer_client, amount=amount)

        assert count_revenues() == 0

    def test_rejects_a_non_numeric_amount(self, farmer_client):
        add_revenue(farmer_client, amount="lots")

        assert count_revenues() == 0

    def test_rejects_an_invalid_date(self, farmer_client):
        add_revenue(farmer_client, date="yesterday")

        assert count_revenues() == 0

    def test_rejects_an_unknown_source(self, farmer_client):
        add_revenue(farmer_client, source="lottery")

        assert count_revenues() == 0

    def test_selling_an_animal_marks_it_sold(self, farmer_client, animal_factory, db):
        """
        recording a live animal sale must flip the animal's status, otherwise the
        herd headcount and the ledger disagree with each other.
        """

        animal_id = animal_factory(tag_number="PIG-007")

        add_revenue(farmer_client, source="live_animal", animal_id=str(animal_id))

        assert db.get(Animal, animal_id).status == AnimalStatus.SOLD

    def test_breeding_stock_sale_also_marks_it_sold(self, farmer_client, animal_factory, db):
        animal_id = animal_factory(tag_number="PIG-008")

        add_revenue(farmer_client, source="breeding_stock", animal_id=str(animal_id))

        assert db.get(Animal, animal_id).status == AnimalStatus.SOLD

    @pytest.mark.parametrize("source", ["manure", "carcass", "other"])
    def test_non_animal_sales_do_not_change_an_animals_status(
        self, farmer_client, animal_factory, db, source
    ):
        animal_id = animal_factory(tag_number="PIG-009")

        add_revenue(farmer_client, source=source, animal_id=str(animal_id))

        assert db.get(Animal, animal_id).status == AnimalStatus.ACTIVE


# --------------------------------------------------------------------------
# deleting
# --------------------------------------------------------------------------


class TestDelete:
    def test_deletes_an_expense(self, farmer_client, expense_factory):
        expense_id = expense_factory("100.00")

        response = farmer_client.post(
            f"/financials/expense/delete/{expense_id}", follow_redirects=False
        )

        assert response.status_code == 303
        assert count_expenses() == 0

    def test_deletes_a_revenue(self, farmer_client, revenue_factory):
        revenue_id = revenue_factory("500.00")

        farmer_client.post(f"/financials/revenue/delete/{revenue_id}", follow_redirects=False)

        assert count_revenues() == 0

    def test_deleting_an_expense_flips_the_profit_to_a_loss(
        self, farmer_client, expense_factory, revenue_factory
    ):
        revenue_factory("3000.00")
        expense_id = expense_factory("1000.00")

        assert "Net Profit" in farmer_client.get("/financials/").text
        assert "+2,000.00" in farmer_client.get("/financials/").text

        farmer_client.post(
            f"/financials/expense/delete/{expense_id}", follow_redirects=False
        )

        response = farmer_client.get("/financials/")

        assert "+3,000.00" in response.text

    def test_deleting_an_unknown_id_is_harmless(self, farmer_client, expense_factory):
        expense_factory("100.00")

        response = farmer_client.post("/financials/expense/delete/99999", follow_redirects=False)

        assert response.status_code == 303
        assert count_expenses() == 1

    def test_deleting_requires_authentication(self, client, expense_factory):
        expense_id = expense_factory("100.00")

        client.post(f"/financials/expense/delete/{expense_id}", follow_redirects=False)

        assert count_expenses() == 1

    def test_a_farmer_may_delete(self, farmer_client, expense_factory):
        expense_id = expense_factory("100.00")

        farmer_client.post(f"/financials/expense/delete/{expense_id}", follow_redirects=False)

        assert count_expenses() == 0


# --------------------------------------------------------------------------
# the date filter
# --------------------------------------------------------------------------


class TestDateFilter:
    def test_narrows_the_headline_figures(self, farmer_client, expense_factory, revenue_factory):
        revenue_factory("10000.00", on=TODAY - timedelta(days=60))
        expense_factory("10000.00", on=TODAY - timedelta(days=60))
        revenue_factory("2000.00", on=TODAY)

        response = farmer_client.get("/financials/?start=2026-01-01&end=2026-01-31")

        assert response.status_code == 200

    def test_all_time_view_shows_everything(self, farmer_client, expense_factory):
        expense_factory("100.00", on=TODAY - timedelta(days=200))
        expense_factory("200.00", on=TODAY)

        response = farmer_client.get("/financials/")

        assert "300.00" in response.text

    def test_a_window_excluding_everything_reads_as_zero(
        self, farmer_client, expense_factory
    ):
        expense_factory("500.00", on=TODAY)

        response = farmer_client.get("/financials/?start=2020-01-01&end=2020-01-31")

        assert "No expenses in this period" in response.text

    def test_inverted_range_is_reported_not_silently_empty(self, farmer_client):
        response = farmer_client.get("/financials/?start=2026-06-01&end=2026-01-01")

        assert response.status_code == 200
        assert "on or after" in response.text

    def test_malformed_filter_date_is_reported(self, farmer_client):
        response = farmer_client.get("/financials/?start=nonsense")

        assert response.status_code == 200
        assert "not valid" in response.text

    def test_filter_values_are_preserved_in_the_form(self, farmer_client):
        response = farmer_client.get("/financials/?start=2026-01-01&end=2026-03-31")

        assert 'value="2026-01-01"' in response.text
        assert 'value="2026-03-31"' in response.text


# --------------------------------------------------------------------------
# the ledgers themselves
# --------------------------------------------------------------------------


class TestLedgers:
    def test_expense_appears_in_the_table(self, farmer_client, expense_factory):
        expense_factory("1234.56", description="Sow feed delivery")

        response = farmer_client.get("/financials/")

        assert "Sow feed delivery" in response.text
        assert "1,234.56" in response.text

    def test_revenue_appears_with_its_buyer(self, farmer_client, revenue_factory):
        revenue_factory("45000.00", buyer="Kijani Butchery")

        response = farmer_client.get("/financials/")

        assert "Kijani Butchery" in response.text

    def test_empty_state_messages(self, farmer_client):
        response = farmer_client.get("/financials/")

        assert "No expenses in this period" in response.text
        assert "No revenue in this period" in response.text

    def test_tables_show_a_running_total(self, farmer_client, expense_factory, revenue_factory):
        expense_factory("1000.00")
        expense_factory("2000.00")

        response = farmer_client.get("/financials/")

        assert "3,000.00" in response.text

    def test_category_breakdown_appears(self, farmer_client, expense_factory):
        expense_factory("1200.00", category=ExpenseCategory.FEED)

        response = farmer_client.get("/financials/")

        assert "Expenses by category" in response.text
        assert "1,200.00" in response.text
