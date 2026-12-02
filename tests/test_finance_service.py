"""
unit tests for the profit/loss engine.

these are the tests that matter most for the application: if "am I making or
losing money" is answered incorrectly, every number on the dashboard and the
financials page is wrong. they exercise ``src.services.finance_service``
directly against the database, with no HTTP involved.

the recurring theme is exactness - amounts are ``Decimal`` everywhere, and the
assertions compare against ``Decimal`` rather than floats so a test cannot pass
by accident because 0.1 + 0.2 happened to round to the same double.

every public coroutine takes ``(db, owner_id, ...)``; ``async_call`` supplies a
session and runs it to completion, and ``owner_id=None`` is the admin-wide
scope.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from src.database.types import money_str, to_decimal
from src.schemas.financials import ExpenseCategory, RevenueSource
from src.services import finance_service as finance
from tests.conftest import async_call

D = Decimal

TODAY = date.today()
YESTERDAY = TODAY - timedelta(days=1)
LAST_MONTH = TODAY - timedelta(days=31)
NEXT_MONTH = TODAY + timedelta(days=31)


# --------------------------------------------------------------------------
# the headline number
# --------------------------------------------------------------------------


class TestSummarize:
    def test_an_empty_ledger_breaks_even(self):
        summary = async_call(finance.summarize, None)

        assert summary.total_revenue == D("0.00")
        assert summary.total_expenses == D("0.00")
        assert summary.net_profit == D("0.00")
        assert summary.margin is None
        assert summary.revenue_count == 0
        assert summary.expense_count == 0
        assert summary.label == "Break-even"
        assert summary.break_even is True
        assert summary.is_profit is False
        assert summary.is_loss is False

    def test_revenue_exceeding_expenses_is_a_profit(self, expense_factory, revenue_factory):
        revenue_factory("1000.00")
        expense_factory("400.00")

        summary = async_call(finance.summarize, None)

        assert summary.total_revenue == D("1000.00")
        assert summary.total_expenses == D("400.00")
        assert summary.net_profit == D("600.00")
        assert summary.margin == D("0.6000")
        assert summary.label == "Profit"
        assert summary.is_profit is True
        assert summary.is_loss is False
        assert summary.break_even is False

    def test_expenses_exceeding_revenue_is_a_loss(self, expense_factory, revenue_factory):
        revenue_factory("400.00")
        expense_factory("1000.00")

        summary = async_call(finance.summarize, None)

        assert summary.net_profit == D("-600.00")
        assert summary.margin == D("-1.5000")
        assert summary.label == "Loss"
        assert summary.is_loss is True
        assert summary.is_profit is False

    def test_equal_revenue_and_expenses_break_even(self, expense_factory, revenue_factory):
        revenue_factory("600.00")
        expense_factory("600.00")

        summary = async_call(finance.summarize, None)

        assert summary.net_profit == D("0.00")
        # revenue is non-zero, so the margin is a real (zero) percentage
        assert summary.margin == D("0.0000")
        assert summary.label == "Break-even"

    def test_expenses_alone_have_no_margin(self, expense_factory):
        expense_factory("250.00")

        summary = async_call(finance.summarize, None)

        assert summary.total_expenses == D("250.00")
        assert summary.net_profit == D("-250.00")
        assert summary.revenue_count == 0
        assert summary.expense_count == 1
        # no revenue means the ratio has no meaning, so it is None rather than 0
        assert summary.margin is None

    def test_sums_are_exact_to_the_cent(self, expense_factory, revenue_factory):
        """
        0.10 + 0.20 is the canonical demonstration of binary floating point
        error. routed through Decimal it must be exactly 0.30.
        """

        revenue_factory("0.10")
        revenue_factory("0.20", on=YESTERDAY)
        expense_factory("0.05")

        summary = async_call(finance.summarize, None)

        assert summary.total_revenue == D("0.30")
        assert summary.total_expenses == D("0.05")
        assert summary.net_profit == D("0.25")

    def test_large_amounts_are_exact(self, revenue_factory, expense_factory):
        revenue_factory("999999.99")
        expense_factory("0.01")

        summary = async_call(finance.summarize, None)

        assert summary.net_profit == D("999999.98")
        # the display formatter also keeps its commas
        assert money_str(summary.net_profit) == "999,999.98"

    def test_counts_each_ledger_separately(self, expense_factory, revenue_factory):
        expense_factory("10.00")
        expense_factory("20.00")
        revenue_factory("50.00")

        summary = async_call(finance.summarize, None)

        assert summary.expense_count == 2
        assert summary.revenue_count == 1

    def test_owner_scope_excludes_another_farm(
        self, expense_factory, revenue_factory, farmer_user, other_user
    ):
        expense_factory("100.00", owner_id=farmer_user.id)
        revenue_factory("300.00", owner_id=farmer_user.id)
        expense_factory("999.00", owner_id=other_user.id)
        revenue_factory("888.00", owner_id=other_user.id)

        summary = async_call(finance.summarize, farmer_user.id)

        assert summary.total_expenses == D("100.00")
        assert summary.total_revenue == D("300.00")
        assert summary.net_profit == D("200.00")

    def test_none_owner_is_the_admin_wide_scope(
        self, expense_factory, revenue_factory, farmer_user, other_user
    ):
        expense_factory("100.00", owner_id=farmer_user.id)
        expense_factory("200.00", owner_id=other_user.id)

        summary = async_call(finance.summarize, None)

        assert summary.total_expenses == D("300.00")
        assert summary.expense_count == 2

    def test_the_window_is_inclusive_at_both_ends(self, expense_factory):
        start = date(2025, 1, 1)
        end = date(2025, 1, 31)

        expense_factory("10.00", on=start)
        expense_factory("20.00", on=date(2025, 1, 15))
        expense_factory("40.00", on=end)
        expense_factory("80.00", on=date(2024, 12, 31))
        expense_factory("160.00", on=date(2025, 2, 1))

        summary = async_call(finance.summarize, None, start=start, end=end)

        assert summary.total_expenses == D("70.00")
        assert summary.expense_count == 3

    def test_a_start_date_alone_leaves_the_end_open(self, expense_factory):
        expense_factory("10.00", on=date(2025, 1, 1))
        expense_factory("20.00", on=date(2025, 6, 1))
        expense_factory("40.00", on=date(2024, 12, 31))

        summary = async_call(finance.summarize, None, start=date(2025, 1, 1))

        assert summary.total_expenses == D("30.00")

    def test_an_end_date_alone_leaves_the_start_open(self, expense_factory):
        expense_factory("10.00", on=date(2024, 6, 1))
        expense_factory("20.00", on=date(2025, 6, 1))

        summary = async_call(finance.summarize, None, end=date(2024, 12, 31))

        assert summary.total_expenses == D("10.00")

    def test_a_single_day_window(self, expense_factory):
        expense_factory("10.00", on=date(2025, 3, 3))
        expense_factory("20.00", on=date(2025, 3, 4))

        summary = async_call(
            finance.summarize, None, start=date(2025, 3, 3), end=date(2025, 3, 3)
        )

        assert summary.total_expenses == D("10.00")

    def test_a_window_with_no_activity_breaks_even(self):
        summary = async_call(
            finance.summarize, None, start=date(1999, 1, 1), end=date(1999, 12, 31)
        )

        assert summary.net_profit == D("0.00")
        assert summary.margin is None


# --------------------------------------------------------------------------
# breakdowns
# --------------------------------------------------------------------------


class TestExpenseBreakdown:
    def test_every_category_is_present_even_at_zero(self):
        items = async_call(finance.expenses_by_category, None)

        assert len(items) == len(ExpenseCategory)
        assert {item.key for item in items} == {c.value for c in ExpenseCategory}
        assert all(item.total == D("0.00") for item in items)
        assert all(item.count == 0 for item in items)

    def test_totals_group_by_category(self, expense_factory):
        expense_factory("100.00", category=ExpenseCategory.FEED)
        expense_factory("50.00", category=ExpenseCategory.FEED)
        expense_factory("75.00", category=ExpenseCategory.MEDICAL)

        items = async_call(finance.expenses_by_category, None)
        by_key = {item.key: item for item in items}

        assert by_key["feed"].total == D("150.00")
        assert by_key["feed"].count == 2
        assert by_key["medical"].total == D("75.00")
        assert by_key["medical"].count == 1

    def test_largest_category_comes_first(self, expense_factory):
        expense_factory("10.00", category=ExpenseCategory.FEED)
        expense_factory("300.00", category=ExpenseCategory.LABOR)
        expense_factory("20.00", category=ExpenseCategory.UTILITIES)

        items = async_call(finance.expenses_by_category, None)

        assert [item.key for item in items[:3]] == ["labor", "utilities", "feed"]
        assert items[0].total == D("300.00")

    def test_shares_are_fractions_of_the_grand_total(self, expense_factory):
        expense_factory("75.00", category=ExpenseCategory.FEED)
        expense_factory("25.00", category=ExpenseCategory.MEDICAL)

        items = async_call(finance.expenses_by_category, None)
        by_key = {item.key: item for item in items}

        assert by_key["feed"].share == pytest.approx(0.75)
        assert by_key["medical"].share == pytest.approx(0.25)
        assert sum(item.share for item in items) == pytest.approx(1.0)

    def test_shares_are_zero_when_there_is_no_spend(self):
        items = async_call(finance.expenses_by_category, None)

        assert all(item.share == 0.0 for item in items)

    def test_labels_are_human_readable(self, expense_factory):
        expense_factory("10.00", category=ExpenseCategory.MEDICAL)

        items = async_call(finance.expenses_by_category, None)
        medical = next(item for item in items if item.key == "medical")

        assert medical.label == "Veterinary / Medication"

    def test_respects_the_owner_scope(
        self, expense_factory, farmer_user, other_user
    ):
        expense_factory("100.00", owner_id=farmer_user.id)
        expense_factory("900.00", owner_id=other_user.id)

        items = async_call(finance.expenses_by_category, farmer_user.id)
        by_key = {item.key: item for item in items}

        assert by_key["feed"].total == D("100.00")

    def test_respects_the_date_window(self, expense_factory):
        expense_factory("10.00", on=date(2025, 1, 10))
        expense_factory("20.00", on=date(2025, 2, 10))

        items = async_call(
            finance.expenses_by_category,
            None,
            start=date(2025, 2, 1),
            end=date(2025, 2, 28),
        )
        feed = next(item for item in items if item.key == "feed")

        assert feed.total == D("20.00")
        assert feed.count == 1


class TestRevenueBreakdown:
    def test_every_source_is_present_even_at_zero(self):
        items = async_call(finance.revenue_by_source, None)

        assert len(items) == len(RevenueSource)
        assert {item.key for item in items} == {s.value for s in RevenueSource}
        assert all(item.total == D("0.00") for item in items)

    def test_totals_group_by_source(self, revenue_factory):
        revenue_factory("1000.00", source=RevenueSource.LIVE_ANIMAL)
        revenue_factory("500.00", source=RevenueSource.LIVE_ANIMAL)
        revenue_factory("200.00", source=RevenueSource.BREEDING_STOCK)

        items = async_call(finance.revenue_by_source, None)
        by_key = {item.key: item for item in items}

        assert by_key["live_animal"].total == D("1500.00")
        assert by_key["live_animal"].count == 2
        assert by_key["breeding_stock"].total == D("200.00")

    def test_largest_source_comes_first(self, revenue_factory):
        revenue_factory("10.00", source=RevenueSource.OTHER)
        revenue_factory("100.00", source=RevenueSource.LIVE_ANIMAL)

        items = async_call(finance.revenue_by_source, None)

        assert items[0].key == "live_animal"
        assert items[-1].total == D("0.00")

    def test_shares_sum_to_one(self, revenue_factory):
        revenue_factory("80.00", source=RevenueSource.LIVE_ANIMAL)
        revenue_factory("20.00", source=RevenueSource.BREEDING_STOCK)

        items = async_call(finance.revenue_by_source, None)

        assert sum(item.share for item in items) == pytest.approx(1.0)

    def test_respects_the_owner_scope(
        self, revenue_factory, farmer_user, other_user
    ):
        revenue_factory("100.00", owner_id=farmer_user.id)
        revenue_factory("900.00", owner_id=other_user.id)

        items = async_call(finance.revenue_by_source, farmer_user.id)
        live = next(item for item in items if item.key == "live_animal")

        assert live.total == D("100.00")


# --------------------------------------------------------------------------
# raw ledger listings
# --------------------------------------------------------------------------


class TestListings:
    def test_expenses_are_newest_first(self, expense_factory):
        old = expense_factory("10.00", on=date(2025, 1, 1))
        new = expense_factory("20.00", on=date(2025, 3, 1))

        rows = async_call(finance.list_expenses, None)

        assert [row.id for row in rows] == [new, old]

    def test_expenses_on_the_same_day_are_newest_id_first(self, expense_factory):
        first = expense_factory("10.00", on=date(2025, 1, 1))
        second = expense_factory("20.00", on=date(2025, 1, 1))

        rows = async_call(finance.list_expenses, None)

        assert [row.id for row in rows] == [second, first]

    def test_the_expense_limit_caps_the_result(self, expense_factory):
        for day in range(1, 6):
            expense_factory("10.00", on=date(2025, 1, day))

        rows = async_call(finance.list_expenses, None, limit=2)

        assert len(rows) == 2
        assert rows[0].date == date(2025, 1, 5)

    def test_expenses_respect_the_owner_scope(
        self, expense_factory, farmer_user, other_user
    ):
        expense_factory("10.00", owner_id=farmer_user.id)
        expense_factory("20.00", owner_id=other_user.id)

        rows = async_call(finance.list_expenses, farmer_user.id)

        assert len(rows) == 1
        assert rows[0].amount == D("10.00")

    def test_expenses_respect_the_date_window(self, expense_factory):
        expense_factory("10.00", on=date(2025, 1, 1))
        expense_factory("20.00", on=date(2025, 2, 1))

        rows = async_call(
            finance.list_expenses, None, start=date(2025, 2, 1), end=date(2025, 2, 28)
        )

        assert [row.amount for row in rows] == [D("20.00")]

    def test_revenues_are_newest_first(self, revenue_factory):
        old = revenue_factory("10.00", on=date(2025, 1, 1))
        new = revenue_factory("20.00", on=date(2025, 3, 1))

        rows = async_call(finance.list_revenues, None)

        assert [row.id for row in rows] == [new, old]

    def test_the_revenue_limit_caps_the_result(self, revenue_factory):
        for day in range(1, 6):
            revenue_factory("10.00", on=date(2025, 1, day))

        rows = async_call(finance.list_revenues, None, limit=3)

        assert len(rows) == 3

    def test_revenues_respect_the_owner_scope(
        self, revenue_factory, farmer_user, other_user
    ):
        revenue_factory("10.00", owner_id=farmer_user.id)
        revenue_factory("20.00", owner_id=other_user.id)

        rows = async_call(finance.list_revenues, farmer_user.id)

        assert len(rows) == 1
        assert rows[0].amount == D("10.00")


# --------------------------------------------------------------------------
# the monthly chart series
# --------------------------------------------------------------------------


class TestMonthlySeries:
    def test_zero_months_is_rejected(self):
        with pytest.raises(ValueError):
            async_call(finance.monthly_series, None, months=0)

    def test_negative_months_is_rejected(self):
        with pytest.raises(ValueError):
            async_call(finance.monthly_series, None, months=-3)

    def test_defaults_to_twelve_points_ending_this_month(self):
        series = async_call(finance.monthly_series, None)

        assert len(series) == 12
        assert (series[-1].year, series[-1].month) == (TODAY.year, TODAY.month)

        indexes = [p.year * 12 + p.month for p in series]
        assert indexes == sorted(indexes)

    def test_empty_months_are_still_emitted(self):
        series = async_call(finance.monthly_series, None, months=3, end=date(2025, 3, 15))

        assert [(p.year, p.month) for p in series] == [
            (2025, 1),
            (2025, 2),
            (2025, 3),
        ]
        assert all(p.revenue == D("0.00") and p.expenses == D("0.00") for p in series)

    def test_amounts_land_in_the_right_month(self, expense_factory, revenue_factory):
        expense_factory("40.00", on=date(2025, 1, 31))
        revenue_factory("100.00", on=date(2025, 1, 1))
        expense_factory("60.00", on=date(2025, 3, 1))

        series = async_call(finance.monthly_series, None, months=3, end=date(2025, 3, 15))
        by_key = {p.key: p for p in series}

        assert by_key["2025-01"].expenses == D("40.00")
        assert by_key["2025-01"].revenue == D("100.00")
        assert by_key["2025-01"].net == D("60.00")
        assert by_key["2025-02"].revenue == D("0.00")
        assert by_key["2025-03"].expenses == D("60.00")

    def test_months_are_ordered_oldest_first(self, expense_factory):
        for month in (1, 2, 3):
            expense_factory("10.00", on=date(2025, month, 5))

        series = async_call(finance.monthly_series, None, months=3, end=date(2025, 3, 15))

        assert [p.month for p in series] == [1, 2, 3]

    def test_the_window_walks_back_across_a_year_boundary(self):
        series = async_call(finance.monthly_series, None, months=3, end=date(2025, 1, 15))

        assert [(p.year, p.month) for p in series] == [
            (2024, 11),
            (2024, 12),
            (2025, 1),
        ]

    def test_activity_outside_the_window_is_excluded(self, expense_factory):
        expense_factory("10.00", on=date(2024, 1, 1))
        expense_factory("20.00", on=date(2025, 1, 1))

        series = async_call(finance.monthly_series, None, months=1, end=date(2025, 1, 15))

        assert len(series) == 1
        assert series[0].expenses == D("20.00")

    def test_respects_the_owner_scope(
        self, expense_factory, farmer_user, other_user
    ):
        expense_factory("10.00", on=date(2025, 1, 5), owner_id=farmer_user.id)
        expense_factory("90.00", on=date(2025, 1, 5), owner_id=other_user.id)

        series = async_call(
            finance.monthly_series, farmer_user.id, months=1, end=date(2025, 1, 15)
        )

        assert series[0].expenses == D("10.00")

    def test_month_point_helpers(self):
        point = finance.MonthPoint(year=2025, month=2, revenue=D("10.00"), expenses=D("4.00"))

        assert point.key == "2025-02"
        assert point.label == "Feb 2025"
        assert point.short_label == "Feb"
        assert point.net == D("6.00")

    def test_a_december_to_january_series_does_not_collide(self, expense_factory):
        """
        month arithmetic with a 1-based month is an off-by-one trap: a naive
        year*12 + month makes December indistinguishable from the next January.
        """

        expense_factory("10.00", on=date(2024, 12, 1))
        expense_factory("20.00", on=date(2025, 1, 1))

        series = async_call(finance.monthly_series, None, months=2, end=date(2025, 1, 15))

        assert [(p.year, p.month) for p in series] == [(2024, 12), (2025, 1)]
        assert [p.expenses for p in series] == [D("10.00"), D("20.00")]


# --------------------------------------------------------------------------
# this month vs all time
# --------------------------------------------------------------------------


class TestMonthlyTotals:
    def test_uses_the_current_calendar_month_by_default(
        self, expense_factory, revenue_factory
    ):
        revenue_factory("100.00", on=TODAY)
        expense_factory("40.00", on=TODAY)
        # outside the month
        expense_factory("999.00", on=LAST_MONTH)
        expense_factory("999.00", on=NEXT_MONTH)

        revenue, expenses, net = async_call(finance.monthly_totals, None)

        assert revenue == D("100.00")
        assert expenses == D("40.00")
        assert net == D("60.00")

    def test_an_explicit_end_anchors_the_month(self, expense_factory, revenue_factory):
        revenue_factory("100.00", on=date(2025, 2, 10))
        expense_factory("40.00", on=date(2025, 2, 20))
        expense_factory("999.00", on=date(2025, 1, 20))

        revenue, expenses, net = async_call(
            finance.monthly_totals, None, end=date(2025, 2, 28)
        )

        assert (revenue, expenses, net) == (D("100.00"), D("40.00"), D("60.00"))

    def test_an_empty_month_is_all_zeroes(self):
        revenue, expenses, net = async_call(
            finance.monthly_totals, None, end=date(1999, 5, 20)
        )

        assert (revenue, expenses, net) == (D("0.00"), D("0.00"), D("0.00"))


# --------------------------------------------------------------------------
# the merged activity feed
# --------------------------------------------------------------------------


class TestRecentTransactions:
    def test_merges_both_ledgers_newest_first(self, expense_factory, revenue_factory):
        revenue_factory("100.00", on=date(2025, 1, 1), buyer="Kijani")
        expense_factory("40.00", on=date(2025, 1, 3), category=ExpenseCategory.FEED)

        transactions = async_call(finance.recent_transactions, None)

        assert [t.kind for t in transactions] == ["expense", "revenue"]
        assert [t.date for t in transactions] == [date(2025, 1, 3), date(2025, 1, 1)]

    def test_the_limit_caps_the_merged_list(self, expense_factory, revenue_factory):
        for day in range(1, 6):
            expense_factory("10.00", on=date(2025, 1, day))
            revenue_factory("20.00", on=date(2025, 1, day))

        transactions = async_call(finance.recent_transactions, None, limit=3)

        assert len(transactions) == 3

    def test_expense_amounts_are_signed_negative(self, expense_factory):
        expense_factory("40.00")

        transaction = async_call(finance.recent_transactions, None)[0]

        assert transaction.kind == "expense"
        assert transaction.amount == D("40.00")
        assert transaction.signed_amount == D("-40.00")

    def test_revenue_amounts_are_signed_positive(self, revenue_factory):
        revenue_factory("100.00")

        transaction = async_call(finance.recent_transactions, None)[0]

        assert transaction.kind == "revenue"
        assert transaction.signed_amount == D("100.00")

    def test_labels_and_counterparties_are_carried_over(
        self, expense_factory, revenue_factory, animal_factory
    ):
        animal_id = animal_factory(tag_number="PIG-777", name="Bacon")
        expense_factory(
            "40.00",
            category=ExpenseCategory.MEDICAL,
            animal_id=animal_id,
            description="Deworming",
        )
        revenue_factory(
            "100.00",
            source=RevenueSource.LIVE_ANIMAL,
            buyer="Kijani",
            description="Sold a boar",
        )

        transactions = async_call(finance.recent_transactions, None)
        by_kind = {t.kind: t for t in transactions}

        assert by_kind["expense"].label == "Veterinary / Medication"
        assert by_kind["expense"].counterparty == "PIG-777"
        assert by_kind["expense"].description == "Deworming"
        assert by_kind["revenue"].label == "Live Animal Sale"
        assert by_kind["revenue"].counterparty == "Kijani"
        assert by_kind["revenue"].description == "Sold a boar"

    def test_an_unlinked_expense_has_no_counterparty(self, expense_factory):
        expense_factory("40.00")

        transaction = async_call(finance.recent_transactions, None)[0]

        assert transaction.counterparty is None

    def test_respects_the_owner_scope(
        self, expense_factory, revenue_factory, farmer_user, other_user
    ):
        expense_factory("10.00", owner_id=farmer_user.id)
        revenue_factory("90.00", owner_id=other_user.id)

        transactions = async_call(finance.recent_transactions, farmer_user.id)

        assert len(transactions) == 1
        assert transactions[0].kind == "expense"

    def test_an_empty_feed(self):
        assert async_call(finance.recent_transactions, None) == []


# --------------------------------------------------------------------------
# the date filter parser
# --------------------------------------------------------------------------


class TestParseDateRange:
    def test_both_blank_is_an_open_range(self):
        assert finance.parse_date_range(None, None) == (None, None, {})
        assert finance.parse_date_range("", "") == (None, None, {})
        assert finance.parse_date_range("   ", "  ") == (None, None, {})

    def test_valid_dates_are_parsed(self):
        start, end, errors = finance.parse_date_range("2025-01-01", "2025-01-31")

        assert start == date(2025, 1, 1)
        assert end == date(2025, 1, 31)
        assert errors == {}

    def test_surrounding_whitespace_is_tolerated(self):
        start, end, errors = finance.parse_date_range(" 2025-01-01 ", " 2025-01-31 ")

        assert (start, end, errors) == (date(2025, 1, 1), date(2025, 1, 31), {})

    def test_only_the_start(self):
        start, end, errors = finance.parse_date_range("2025-02-01", None)

        assert (start, end, errors) == (date(2025, 2, 1), None, {})

    def test_only_the_end(self):
        start, end, errors = finance.parse_date_range(None, "2025-02-01")

        assert (start, end, errors) == (None, date(2025, 2, 1), {})

    def test_an_invalid_start_is_reported(self):
        start, end, errors = finance.parse_date_range("not-a-date", "2025-02-01")

        assert start is None
        assert end == date(2025, 2, 1)
        assert errors == {"start": "Start date is not valid"}

    def test_an_invalid_end_is_reported(self):
        start, end, errors = finance.parse_date_range("2025-02-01", "31/02/2025")

        assert start == date(2025, 2, 1)
        assert end is None
        assert errors == {"end": "End date is not valid"}

    def test_both_invalid_are_reported(self):
        _start, _end, errors = finance.parse_date_range("nope", "also-nope")

        assert set(errors) == {"start", "end"}

    def test_an_inverted_range_is_rejected(self):
        start, end, errors = finance.parse_date_range("2025-03-01", "2025-01-01")

        assert start == date(2025, 3, 1)
        assert end == date(2025, 1, 1)
        assert errors == {"end": "End date must be on or after the start date"}

    def test_the_same_day_is_a_valid_range(self):
        start, end, errors = finance.parse_date_range("2025-03-01", "2025-03-01")

        assert (start, end, errors) == (date(2025, 3, 1), date(2025, 3, 1), {})

    def test_a_date_time_string_is_rejected(self):
        """the filter submits an <input type="date">, so a full timestamp is wrong."""

        _start, _end, errors = finance.parse_date_range("2025-03-01T10:00:00", None)

        assert "start" in errors


# --------------------------------------------------------------------------
# small helpers that the templates rely on
# --------------------------------------------------------------------------


class TestValueHelpers:
    def test_money_str_groups_thousands(self):
        assert money_str(D("1234567.8")) == "1,234,567.80"

    def test_to_decimal_quantises(self):
        assert to_decimal("10.005") == D("10.01")
        assert to_decimal(0.1) == D("0.10")
