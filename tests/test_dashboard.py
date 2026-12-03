"""
tests for the farm dashboard and the public pages around it.

the dashboard is the page a farmer opens first, so it has to stay honest about
the money. the page deliberately shows three horizons - all time, this year and
this month - because they answer different questions, so the money tests pin
down which horizon a figure belongs to by slicing the rendered HTML into the
card it came from.
"""

from datetime import date, datetime
from decimal import Decimal

import pytest

from src.database.types import money_str
from src.schemas.animals import AnimalStatus
from src.services import finance_service
from src.templating import signed_money
from tests.conftest import TestingSessionLocal, async_call

TODAY = date.today()
YEAR_START = date(TODAY.year, 1, 1)
MONTH_NAME = datetime.now().strftime("%B")


def section(text: str, start_marker: str, end_marker: str) -> str:
    """the slice of rendered HTML between two markers, for scoped assertions."""

    start = text.index(start_marker)
    end = text.index(end_marker, start)

    return text[start:end]


# --------------------------------------------------------------------------
# access and the public landing page
# --------------------------------------------------------------------------


class TestAccess:
    def test_anonymous_is_redirected_from_the_dashboard(self, client):
        response = client.get("/dashboard", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/login"

    def test_renders_for_a_farmer(self, farmer_client):
        assert farmer_client.get("/dashboard").status_code == 200

    def test_renders_for_an_admin(self, admin_client):
        assert admin_client.get("/dashboard").status_code == 200

    def test_the_dashboard_greets_the_signed_in_user(self, farmer_client):
        response = farmer_client.get("/dashboard")

        assert "Farm Dashboard" in response.text
        assert "Welcome back, farmer" in response.text

    def test_an_anonymous_visitor_gets_the_public_homepage(self, client):
        response = client.get("/")

        assert response.status_code == 200
        assert "/api/contact" in response.text
        assert "Send message" in response.text

    def test_a_signed_in_visitor_is_sent_to_the_dashboard(self, farmer_client):
        response = farmer_client.get("/", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/dashboard"


# --------------------------------------------------------------------------
# the headline money tiles
# --------------------------------------------------------------------------


class TestHeadline:
    def test_a_profit_is_shown_with_its_sign(
        self, farmer_client, revenue_factory, expense_factory
    ):
        revenue_factory("1000.00")
        expense_factory("400.00")

        response = farmer_client.get("/dashboard")

        assert "Profit (all time)" in response.text
        assert "+600.00" in response.text
        assert "Margin 60.0%" in response.text

    def test_a_loss_is_shown_with_its_sign(
        self, farmer_client, revenue_factory, expense_factory
    ):
        revenue_factory("400.00")
        expense_factory("1000.00")

        response = farmer_client.get("/dashboard")

        assert "Loss (all time)" in response.text
        assert "-600.00" in response.text

    def test_break_even_is_named_not_signed(
        self, farmer_client, revenue_factory, expense_factory
    ):
        revenue_factory("500.00")
        expense_factory("500.00")

        response = farmer_client.get("/dashboard")

        assert "Break-even (all time)" in response.text
        assert "+0.00" in response.text

    def test_an_empty_ledger_breaks_even(self, farmer_client):
        response = farmer_client.get("/dashboard")

        assert "Break-even (all time)" in response.text
        assert "No revenue yet" in response.text
        assert "+0.00" in response.text

    def test_revenue_and_expense_totals_are_rendered(
        self, farmer_client, revenue_factory, expense_factory
    ):
        revenue_factory("1234.56")
        expense_factory("78.90")

        response = farmer_client.get("/dashboard")

        assert "Total Revenue" in response.text
        assert "1,234.56" in response.text
        assert "Total Expenses" in response.text
        assert "78.90" in response.text

    def test_counts_are_shown_beside_each_total(
        self, farmer_client, revenue_factory, expense_factory
    ):
        revenue_factory("100.00")
        expense_factory("40.00")

        response = farmer_client.get("/dashboard")

        assert "1 sale" in response.text
        assert "1 entry" in response.text

    def test_the_all_time_scope_is_labelied(self, farmer_client):
        assert "(all time)" in farmer_client.get("/dashboard").text


class TestTimeHorizons:
    def test_the_month_and_year_cards_are_labelled(self, farmer_client):
        response = farmer_client.get("/dashboard")

        assert f"This month ({MONTH_NAME})" in response.text
        assert f"This year ({TODAY.year})" in response.text

    def test_the_month_card_uses_only_this_months_entries(
        self, farmer_client, farmer_user, revenue_factory, expense_factory
    ):
        revenue_factory("500.00")
        expense_factory("125.00")
        # well outside the current month and year
        revenue_factory("9999.00", on=date(TODAY.year - 2, 1, 1))
        expense_factory("8888.00", on=date(TODAY.year - 2, 1, 1))

        response = farmer_client.get("/dashboard")
        month_block = section(response.text, "This month (", "This year (")

        month_revenue, month_expenses, month_net = async_call(
            finance_service.monthly_totals, farmer_user.id
        )

        assert money_str(month_revenue) in month_block
        assert money_str(month_expenses) in month_block
        assert signed_money(month_net) in month_block
        assert "9,999.00" not in month_block
        assert "8,888.00" not in month_block

    def test_the_year_card_excludes_a_previous_year(
        self, farmer_client, farmer_user, revenue_factory, expense_factory
    ):
        revenue_factory("111.11")
        expense_factory("22.22")
        revenue_factory("9999.00", on=date(TODAY.year - 2, 1, 1))
        expense_factory("8888.00", on=date(TODAY.year - 2, 1, 1))

        response = farmer_client.get("/dashboard")
        year_block = section(response.text, "This year (", "Herd status")

        year = async_call(finance_service.summarize, farmer_user.id, start=YEAR_START)

        assert money_str(year.total_revenue) in year_block
        assert money_str(year.total_expenses) in year_block
        assert signed_money(year.net_profit) in year_block
        assert "9,999.00" not in year_block
        assert "8,888.00" not in year_block

    def test_the_all_time_tile_still_includes_older_entries(
        self, farmer_client, revenue_factory
    ):
        revenue_factory("9999.00", on=date(TODAY.year - 2, 1, 1))

        response = farmer_client.get("/dashboard")
        headline = section(response.text, "Profit (all time)", "Total Revenue")

        assert "9,999.00" in headline


# --------------------------------------------------------------------------
# herd summary
# --------------------------------------------------------------------------


class TestHerdSummary:
    def test_the_active_headcount_is_shown(self, farmer_client, animal_factory):
        animal_factory(tag_number="PIG-001", status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="PIG-002", status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="PIG-003", status=AnimalStatus.SOLD)

        response = farmer_client.get("/dashboard")

        assert "Active Animals" in response.text
        # the KPI subtext is the average weight, the value is the headcount
        assert "No weights logged" in response.text

    def test_the_status_breakdown_is_shown(self, farmer_client, animal_factory):
        animal_factory(tag_number="PIG-001", status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="PIG-002", status=AnimalStatus.SOLD)
        animal_factory(tag_number="PIG-003", status=AnimalStatus.CULLED)

        response = farmer_client.get("/dashboard")
        herd = section(response.text, "Herd status", "Manage the herd")

        assert "Active" in herd
        assert "Sold" in herd
        assert "Culled" in herd
        assert "Deceased" in herd

    def test_the_average_weight_of_the_active_herd(
        self, farmer_client, animal_factory
    ):
        animal_factory(
            tag_number="PIG-001", status=AnimalStatus.ACTIVE, current_weight=40.0
        )
        animal_factory(
            tag_number="PIG-002", status=AnimalStatus.ACTIVE, current_weight=60.0
        )
        animal_factory(
            tag_number="PIG-003", status=AnimalStatus.SOLD, current_weight=999.0
        )

        response = farmer_client.get("/dashboard")

        assert "50.0 kg avg" in response.text

    def test_no_weighed_animals_says_so(self, farmer_client, animal_factory):
        animal_factory(tag_number="PIG-001", current_weight=None)

        response = farmer_client.get("/dashboard")

        assert "No weights logged" in response.text

    def test_an_empty_herd_is_all_zeroes(self, farmer_client):
        response = farmer_client.get("/dashboard")
        herd = section(response.text, "Herd status", "Manage the herd")

        assert "0" in herd

    def test_a_farmer_only_counts_their_own_herd(
        self, farmer_client, animal_factory, other_user
    ):
        animal_factory(tag_number="MINE", current_weight=40.0)
        animal_factory(owner_id=other_user.id, tag_number="THEIRS", current_weight=60.0)

        response = farmer_client.get("/dashboard")

        assert "40.0 kg avg" in response.text
        assert "50.0 kg avg" not in response.text

    def test_an_admin_counts_every_farms_herd(
        self, admin_client, animal_factory, other_user
    ):
        animal_factory(tag_number="FARM-A", current_weight=40.0)
        animal_factory(owner_id=other_user.id, tag_number="FARM-B", current_weight=60.0)

        response = admin_client.get("/dashboard")

        assert "50.0 kg avg" in response.text


# --------------------------------------------------------------------------
# expense breakdown
# --------------------------------------------------------------------------


class TestExpenseBreakdown:
    def test_categories_with_spend_are_listed(
        self, farmer_client, expense_factory
    ):
        from src.schemas.financials import ExpenseCategory

        expense_factory("300.00", category=ExpenseCategory.FEED)
        expense_factory("100.00", category=ExpenseCategory.MEDICAL)

        response = farmer_client.get("/dashboard")
        breakdown = section(response.text, "Where the money goes", "Recent activity")

        assert "Where the money goes" in response.text
        assert "Feed" in breakdown
        assert "Veterinary / Medication" in breakdown
        assert "300.00" in breakdown
        assert "100.00" in breakdown

    def test_the_share_is_a_percentage(self, farmer_client, expense_factory):
        from src.schemas.financials import ExpenseCategory

        expense_factory("300.00", category=ExpenseCategory.FEED)
        expense_factory("100.00", category=ExpenseCategory.MEDICAL)

        response = farmer_client.get("/dashboard")
        breakdown = section(response.text, "Where the money goes", "Recent activity")

        assert "75.0%" in breakdown
        assert "25.0%" in breakdown

    def test_categories_with_no_spend_are_omitted(
        self, farmer_client, expense_factory
    ):
        from src.schemas.financials import ExpenseCategory

        expense_factory("300.00", category=ExpenseCategory.FEED)

        response = farmer_client.get("/dashboard")
        breakdown = section(response.text, "Where the money goes", "Recent activity")

        assert "Feed" in breakdown
        assert "Utilities" not in breakdown

    def test_no_expenses_shows_the_empty_state(self, farmer_client):
        response = farmer_client.get("/dashboard")

        assert "No expenses recorded yet" in response.text

    def test_a_farmer_only_sees_their_own_spend(
        self, farmer_client, expense_factory, other_user
    ):
        from src.schemas.financials import ExpenseCategory

        expense_factory("10.00", category=ExpenseCategory.FEED)
        expense_factory(
            "999.00", owner_id=other_user.id, category=ExpenseCategory.MEDICAL
        )

        response = farmer_client.get("/dashboard")
        breakdown = section(response.text, "Where the money goes", "Recent activity")

        assert "Feed" in breakdown
        assert "Veterinary / Medication" not in breakdown


# --------------------------------------------------------------------------
# recent activity
# --------------------------------------------------------------------------


class TestRecentActivity:
    def test_both_ledgers_appear(self, farmer_client, expense_factory, revenue_factory):
        expense_factory("100.00", description="Sow feed")
        revenue_factory("250.00", buyer="Kijani", description="Boar sale")

        response = farmer_client.get("/dashboard")
        feed = response.text.split("Recent activity", 1)[1]

        assert "Expense" in feed
        assert "Revenue" in feed
        assert "Sow feed" in feed
        assert "Boar sale" in feed
        assert "-100.00" in feed
        assert "+250.00" in feed

    def test_the_newest_entry_comes_first(
        self, farmer_client, expense_factory, revenue_factory
    ):
        expense_factory(
            "100.00", on=date(2025, 1, 1), description="Older expense"
        )
        revenue_factory(
            "250.00", on=date(2025, 3, 1), description="Newer revenue"
        )

        response = farmer_client.get("/dashboard")
        feed = response.text.split("Recent activity", 1)[1]

        assert feed.index("Newer revenue") < feed.index("Older expense")

    def test_the_feed_is_capped_at_eight_entries(
        self, farmer_client, expense_factory
    ):
        for day in range(1, 11):
            expense_factory("10.00", on=date(2025, 1, day), description=f"Entry {day}")

        response = farmer_client.get("/dashboard")
        feed = response.text.split("Recent activity", 1)[1]

        badge_rows = feed.count('class="badge badge--danger"')
        assert badge_rows == 8

    def test_an_empty_feed_says_so(self, farmer_client):
        response = farmer_client.get("/dashboard")

        assert "Nothing recorded yet" in response.text

    def test_a_farmer_only_sees_their_own_activity(
        self, farmer_client, expense_factory, other_user
    ):
        expense_factory("10.00", description="Mine")
        expense_factory("20.00", owner_id=other_user.id, description="Theirs")

        response = farmer_client.get("/dashboard")
        feed = response.text.split("Recent activity", 1)[1]

        assert "Mine" in feed
        assert "Theirs" not in feed


# --------------------------------------------------------------------------
# the 12 month chart
# --------------------------------------------------------------------------


class TestMonthlyChart:
    def test_the_chart_always_has_twelve_bars(self, farmer_client):
        response = farmer_client.get("/dashboard")

        assert "Last 12 months" in response.text
        assert response.text.count('class="month-col"') == 12

    def test_the_current_month_is_labelled(self, farmer_client):
        import calendar

        response = farmer_client.get("/dashboard")

        assert calendar.month_abbr[TODAY.month] in response.text
        assert str(TODAY.year) in response.text

    def test_this_months_totals_appear_in_bar_tooltips(
        self, farmer_client, revenue_factory, expense_factory
    ):
        revenue_factory("100.00")
        expense_factory("40.00")

        response = farmer_client.get("/dashboard")

        assert "Revenue 100.00" in response.text
        assert "Expenses 40.00" in response.text

    def test_an_empty_chart_still_renders(self, farmer_client):
        response = farmer_client.get("/dashboard")

        assert "Revenue 0.00" in response.text
        assert "Expenses 0.00" in response.text


# --------------------------------------------------------------------------
# the static informational pages
# --------------------------------------------------------------------------


class TestPublicPages:
    def test_the_changelog_renders(self, client):
        response = client.get("/changelog")

        assert response.status_code == 200

    def test_the_privacy_policy_renders(self, client):
        response = client.get("/privacy-policy")

        assert response.status_code == 200

    def test_unknown_pages_return_the_html_404(self, client):
        response = client.get("/no-such-page")

        assert response.status_code == 404
        assert "That page does not exist" in response.text

    def test_unknown_api_paths_return_json_when_asked(self, client):
        response = client.get("/no-such-page", headers={"accept": "application/json"})

        assert response.status_code == 404
        assert response.json()["detail"] == "Not found"
