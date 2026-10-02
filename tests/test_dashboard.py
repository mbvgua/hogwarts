"""
tests for the farm dashboard (MVP section 3.C).

the dashboard is the page a farmer opens first, so it has to stay honest about
the money. the page deliberately shows three horizons - all time, this year and
this month - because they answer different questions, so most of the money tests
pin down which horizon a figure belongs to.
"""

from datetime import date, timedelta
from decimal import Decimal

from src.schemas.animals import AnimalStatus
from src.services import finance_service
from tests.conftest import TestingSessionLocal

TODAY = date.today()
YEAR_START = date(TODAY.year, 1, 1)


class TestAccess:
    def test_anonymous_is_redirected_to_login(self, client):
        response = client.get("/", follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/login"

    def test_renders_for_a_farmer(self, farmer_client):
        assert farmer_client.get("/").status_code == 200

    def test_renders_for_an_admin(self, admin_client):
        assert admin_client.get("/").status_code == 200

    def test_greets_the_signed_in_user(self, farmer_client):
        assert "Welcome back" in farmer_client.get("/").text

    def test_never_shows_another_user_s_password(self, farmer_client):
        assert farmer_client.get("/").text.count("password") == 0


class TestAllTimeSummary:
    def test_starts_at_zero_on_an_empty_ledger(self, farmer_client):
        response = farmer_client.get("/")

        assert response.status_code == 200
        assert "Break-even" in response.text

    def test_reports_total_revenue(self, farmer_client, revenue_factory):
        revenue_factory("45000.00")

        assert "45,000.00" in farmer_client.get("/").text

    def test_reports_total_expenses(self, farmer_client, expense_factory):
        expense_factory("12500.00")

        assert "12,500.00" in farmer_client.get("/").text

    def test_spans_the_whole_history_not_just_this_month(
        self, farmer_client, expense_factory
    ):
        """
        all time is the headline card, so a last-month entry must still appear
        there even though it is excluded from "this month".
        """

        expense_factory("9999.00", on=TODAY - timedelta(days=45))

        assert "9,999.00" in farmer_client.get("/").text

    def test_profit_when_earned_exceeds_spent(
        self, farmer_client, expense_factory, revenue_factory
    ):
        revenue_factory("10000.00")
        expense_factory("2500.00")

        response = farmer_client.get("/")

        assert "Profit (all time)" in response.text
        assert "+7,500.00" in response.text

    def test_loss_when_spent_exceeds_earned(
        self, farmer_client, expense_factory, revenue_factory
    ):
        revenue_factory("1000.00")
        expense_factory("4000.00")

        response = farmer_client.get("/")

        assert "Loss (all time)" in response.text
        assert "-3,000.00" in response.text

    def test_margin_percentage(self, farmer_client, expense_factory, revenue_factory):
        revenue_factory("10000.00")
        expense_factory("5000.00")

        assert "Margin 50.0%" in farmer_client.get("/").text

    def test_negative_margin_in_a_bad_month(
        self, farmer_client, expense_factory, revenue_factory
    ):
        revenue_factory("1000.00")
        expense_factory("2000.00")

        assert "-100.0%" in farmer_client.get("/").text

    def test_no_revenue_yet_gives_no_margin(
        self, farmer_client, expense_factory
    ):
        """
        the original summary divided by zero here and took the page down with it.
        with no sales there is no meaningful margin, so it is not shown.
        """

        expense_factory("100.00")

        response = farmer_client.get("/")

        assert response.status_code == 200
        assert "No revenue yet" in response.text

    def test_counts_entries(self, farmer_client, expense_factory, revenue_factory):
        expense_factory("100.00")
        expense_factory("200.00")
        revenue_factory("500.00")

        response = farmer_client.get("/").text

        assert "2 entries" in response
        assert "1 sale" in response

    def test_agrees_with_the_financials_page(
        self, farmer_client, expense_factory, revenue_factory
    ):
        """
        two different answers to "how did the farm do?" would be the worst kind of
        bug here, so the same ledger must produce the same all-time net on both
        pages.
        """

        revenue_factory("30000.00")
        expense_factory("12500.50")

        dashboard = farmer_client.get("/").text
        financials = farmer_client.get("/financials/").text

        with TestingSessionLocal() as db:
            summary = finance_service.summarize(db)

        assert summary.net_profit == Decimal("17499.50")
        assert f"{summary.net_profit:,.2f}" in dashboard
        assert f"{summary.net_profit:,.2f}" in financials


class TestShortHorizons:
    def test_this_month_excludes_last_month(self, db, expense_factory):
        """
        the all-time card and the "this month" card are different questions, so
        an entry from six weeks ago must move the first without moving the
        second.
        """

        expense_factory("9999.00", on=TODAY - timedelta(days=45))

        with TestingSessionLocal() as session:
            all_time = finance_service.summarize(session)
            revenue, expenses, net = finance_service.monthly_totals(session)

        assert all_time.total_expenses == Decimal("9999.00")
        assert expenses == Decimal("0.00")
        assert net == Decimal("0.00")

    def test_this_month_includes_a_todays_entry(self, db, expense_factory):
        expense_factory("1500.00", on=TODAY)

        with TestingSessionLocal() as session:
            _, expenses, _ = finance_service.monthly_totals(session)

        assert expenses == Decimal("1500.00")

    def test_this_month_excludes_a_future_dated_entry(self, db, expense_factory):
        """a typo'd date in the future must not inflate the current month"""

        expense_factory("3000.00", on=TODAY + timedelta(days=10))

        with TestingSessionLocal() as session:
            _, expenses, _ = finance_service.monthly_totals(session)

        assert expenses == Decimal("0.00")

    def test_year_to_date_excludes_last_year(self, db, expense_factory):
        expense_factory("4000.00", on=date(TODAY.year - 1, 6, 1))

        with TestingSessionLocal() as session:
            all_time = finance_service.summarize(session)
            year_to_date = finance_service.summarize(session, start=YEAR_START, end=TODAY)

        assert all_time.total_expenses == Decimal("4000.00")
        assert year_to_date.total_expenses == Decimal("0.00")

    def test_an_old_figure_still_reaches_the_page(self, farmer_client, expense_factory):
        expense_factory("9999.00", on=TODAY - timedelta(days=45))

        assert "9,999.00" in farmer_client.get("/").text

    def test_year_to_date_net_is_labelled(self, farmer_client, expense_factory, revenue_factory):
        revenue_factory("20000.00", on=TODAY)
        expense_factory("5000.00", on=TODAY)

        response = farmer_client.get("/")

        assert f"Year to date ({TODAY.year})" in response.text
        assert "+15,000.00" in response.text

    def test_month_net_is_labelled(self, farmer_client, expense_factory, revenue_factory):
        revenue_factory("9000.00", on=TODAY)
        expense_factory("3000.00", on=TODAY)

        response = farmer_client.get("/")

        assert "This month" in response.text
        assert "+6,000.00" in response.text

    def test_a_loss_this_month_is_signed(self, farmer_client, expense_factory):
        expense_factory("700.00", on=TODAY)

        response = farmer_client.get("/")

        assert "-700.00" in response.text


class TestHerdSummary:
    def test_counts_the_active_herd(self, farmer_client, animal_factory):
        animal_factory(tag_number="PIG-001", status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="PIG-002", status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="PIG-003", status=AnimalStatus.SOLD)

        response = farmer_client.get("/")

        assert "Active Animals" in response.text
        assert "2" in response.text

    def test_reports_the_average_weight(self, farmer_client, animal_factory):
        animal_factory(tag_number="PIG-001", current_weight=40.0, status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="PIG-002", current_weight=60.0, status=AnimalStatus.ACTIVE)

        assert "50.0 kg avg" in farmer_client.get("/").text

    def test_no_weights_gives_an_explanatory_subtitle(
        self, farmer_client, animal_factory
    ):
        animal_factory(current_weight=None, status=AnimalStatus.ACTIVE)

        response = farmer_client.get("/")

        assert "No weights logged" in response.text
        assert "kg avg" not in response.text

    def test_an_empty_herd_also_says_so(self, farmer_client):
        assert "No weights logged" in farmer_client.get("/").text

    def test_sold_animals_are_excluded_from_the_average(
        self, farmer_client, animal_factory
    ):
        """
        a sold pig has left the herd, so counting its final weight would drag the
        average of the animals still being fattened.
        """

        animal_factory(tag_number="PIG-001", current_weight=100.0, status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="PIG-002", current_weight=300.0, status=AnimalStatus.SOLD)

        assert "100.0 kg avg" in farmer_client.get("/").text

    def test_breaks_the_herd_down_by_status(self, farmer_client, animal_factory):
        animal_factory(tag_number="PIG-001", status=AnimalStatus.ACTIVE)
        animal_factory(tag_number="PIG-002", status=AnimalStatus.SOLD)
        animal_factory(tag_number="PIG-003", status=AnimalStatus.CULLED)

        response = farmer_client.get("/")

        for label in ("Active", "Sold", "Culled"):
            assert label in response.text


class TestExpenseBreakdown:
    def test_lists_where_the_money_went(self, farmer_client, expense_factory):
        expense_factory("1200.00", category="feed")
        expense_factory("800.00", category="medical")

        response = farmer_client.get("/")

        assert "Where the money goes" in response.text
        assert "1,200.00" in response.text
        assert "800.00" in response.text

    def test_empty_state_prompts_the_first_entry(self, farmer_client):
        response = farmer_client.get("/")

        assert "No expenses recorded yet" in response.text

    def test_same_category_entries_are_summed(self, farmer_client, expense_factory):
        expense_factory("1200.00", category="feed")
        expense_factory("800.00", category="feed")

        with TestingSessionLocal() as session:
            breakdown = finance_service.expenses_by_category(session)

        feed = next(item for item in breakdown if item.key == "feed")

        assert feed.total == Decimal("2000.00")
        assert feed.count == 2
        assert "2,000.00" in farmer_client.get("/").text


class TestRecentActivity:
    def test_lists_the_most_recent_expense(self, farmer_client, expense_factory):
        expense_factory("777.00", on=TODAY, description="Injector needles")

        response = farmer_client.get("/")

        assert "777.00" in response.text
        assert "Injector needles" in response.text

    def test_lists_the_most_recent_sale_with_its_buyer(self, farmer_client, revenue_factory):
        revenue_factory("45000.00", on=TODAY, buyer="Kijani Butchery")

        response = farmer_client.get("/")

        assert "Kijani Butchery" in response.text
        assert "45,000.00" in response.text

    def test_shows_an_empty_state(self, farmer_client):
        assert "Nothing recorded yet" in farmer_client.get("/").text

    def test_caps_the_list(self, farmer_client, expense_factory):
        for i in range(12):
            expense_factory(f"{i + 1}.00", on=TODAY, description=f"Item {i:02d}")

        response = farmer_client.get("/")

        assert "Item 11" in response.text
        assert "Item 03" not in response.text

    def test_newest_entry_comes_first(self, farmer_client, expense_factory):
        expense_factory("111.00", on=TODAY - timedelta(days=3), description="Older entry")
        expense_factory("222.00", on=TODAY, description="Newest entry")

        response = farmer_client.get("/")

        assert response.text.index("Newest entry") < response.text.index("Older entry")

    def test_labels_both_directions(self, farmer_client, expense_factory, revenue_factory):
        expense_factory("100.00", on=TODAY, description="Feed bag")
        revenue_factory("200.00", on=TODAY, buyer="Buyer")

        response = farmer_client.get("/")

        assert "Revenue" in response.text
        assert "Expense" in response.text

    def test_an_expense_is_signed_negative(self, farmer_client, expense_factory):
        expense_factory("500.00", on=TODAY, description="Feed bag")

        assert "-500.00" in farmer_client.get("/").text

    def test_a_sale_is_signed_positive(self, farmer_client, revenue_factory):
        revenue_factory("500.00", on=TODAY)

        assert "+500.00" in farmer_client.get("/").text


class TestMonthlyChart:
    def test_has_twelve_month_columns_on_an_empty_ledger(self, farmer_client):
        """
        the original chart was built from the months that happened to have
        records, so a new or dormant farm rendered a blank box.
        """

        response = farmer_client.get("/")

        assert response.text.count('class="month-col"') == 12

    def test_recent_records_still_produce_a_chart(self, farmer_client, expense_factory):
        expense_factory("100.00", on=TODAY)

        assert farmer_client.get("/").text.count('class="month-col"') == 12

    def test_only_very_old_records_still_produce_a_chart(
        self, farmer_client, expense_factory
    ):
        """a farm that stopped trading two years ago must not lose its chart"""

        expense_factory("100.00", on=TODAY - timedelta(days=800))

        assert farmer_client.get("/").text.count('class="month-col"') == 12

    def test_month_labels_are_present(self, farmer_client):
        response = farmer_client.get("/")

        assert 'class="month-label"' in response.text
        assert 'class="month-year"' in response.text

    def test_tooltips_carry_the_exact_figures(
        self, farmer_client, expense_factory, revenue_factory
    ):
        """
        a bar length cannot convey cents, so each bar states its own value in a
        title attribute.
        """

        expense_factory("1500.00", on=TODAY)
        revenue_factory("5000.00", on=TODAY)

        response = farmer_client.get("/")

        assert 'title="Expenses 1,500.00"' in response.text
        assert 'title="Revenue 5,000.00"' in response.text

    def test_each_column_shows_its_own_net(self, farmer_client, expense_factory):
        expense_factory("777.00", on=TODAY)

        assert "-777.00" in farmer_client.get("/").text

    def test_a_zero_ledger_renders_zero_height_bars(self, farmer_client):
        response = farmer_client.get("/")

        assert "height: 0.0%" in response.text

    def test_the_series_length_is_configurable(self, db):
        with TestingSessionLocal() as session:
            assert len(finance_service.monthly_series(session, months=12)) == 12
            assert len(finance_service.monthly_series(session, months=6)) == 6
            assert len(finance_service.monthly_series(session, months=3)) == 3

    def test_an_empty_ledger_gives_zeroed_points(self, db):
        with TestingSessionLocal() as session:
            series = finance_service.monthly_series(session, months=6)

        assert len(series) == 6
        assert all(point.revenue == Decimal("0.00") for point in series)
        assert all(point.expenses == Decimal("0.00") for point in series)
        assert all(point.net == Decimal("0.00") for point in series)

    def test_a_ledger_with_no_activity_does_not_explode(self, db):
        with TestingSessionLocal() as session:
            revenue, expenses, net = finance_service.monthly_totals(session)

        assert revenue == expenses == net == Decimal("0.00")