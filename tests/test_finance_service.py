"""
unit tests for the profit/loss engine.

these are the tests that matter most for the application: if "am I making or
losing money" is answered incorrectly, every number on the dashboard and the
financials page is wrong. they exercise src/services/finance_service.py
directly against the database, with no HTTP involved.

the recurring theme is exactness - amounts are Decimal everywhere, and the
assertions use Decimal rather than floats so a test cannot pass by accident
because 0.1 + 0.2 happened to round to the same double.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from src.database.types import money_str, to_decimal
from src.schemas.financials import ExpenseCategory, RevenueSource
from src.services import finance_service as finance

D = Decimal

TODAY = date.today()
YESTERDAY = TODAY - timedelta(days=1)
LAST_MONTH = TODAY - timedelta(days=30)


# --------------------------------------------------------------------------
# the headline number
# --------------------------------------------------------------------------


class TestSummarize:
    def test_empty_database_is_break_even_not_an_error(self, db):
        summary = finance.summarize(db)

        assert summary.total_revenue == D("0.00")
        assert summary.total_expenses == D("0.00")
        assert summary.net_profit == D("0.00")
        assert summary.break_even
        assert not summary.is_profit
        assert not summary.is_loss
        assert summary.label == "Break-even"

    def test_revenue_only_is_profit(self, db, revenue_factory):
        revenue_factory("1000.00")

        summary = finance.summarize(db)

        assert summary.total_revenue == D("1000.00")
        assert summary.total_expenses == D("0.00")
        assert summary.net_profit == D("1000.00")
        assert summary.is_profit
        assert summary.label == "Profit"

    def test_expenses_only_is_a_loss(self, db, expense_factory):
        expense_factory("750.25")

        summary = finance.summarize(db)

        assert summary.total_expenses == D("750.25")
        assert summary.net_profit == D("-750.25")
        assert summary.is_loss
        assert summary.label == "Loss"

    def test_net_is_revenue_minus_expenses(self, db, expense_factory, revenue_factory):
        revenue_factory("5000.00")
        expense_factory("1200.00")
        expense_factory("800.50")

        summary = finance.summarize(db)

        assert summary.total_revenue == D("5000.00")
        assert summary.total_expenses == D("2000.50")
        assert summary.net_profit == D("2999.50")

    def test_exactly_break_even(self, db, expense_factory, revenue_factory):
        revenue_factory("400.00")
        expense_factory("400.00")

        summary = finance.summarize(db)

        assert summary.net_profit == D("0.00")
        assert summary.break_even
        # a signed zero must not be reported as a profit or a loss
        assert not summary.is_profit
        assert not summary.is_loss

    def test_counts_records(self, db, expense_factory, revenue_factory):
        expense_factory("10.00")
        expense_factory("20.00")
        revenue_factory("100.00")

        summary = finance.summarize(db)

        assert summary.expense_count == 2
        assert summary.revenue_count == 1

    def test_decimal_arithmetic_has_no_float_drift(self, db, expense_factory, revenue_factory):
        """
        the whole reason Money is a Decimal column. ten 0.10 expenses is exactly
        1.00; with float storage the sum drifts and the test would be flaky.
        """

        for _ in range(10):
            expense_factory("0.10")
        revenue_factory("1.00")

        summary = finance.summarize(db)

        assert summary.total_expenses == D("1.00")
        assert summary.net_profit == D("0.00")

    def test_many_thirds_still_exact(self, db, expense_factory, revenue_factory):
        """0.01 x 300 summed repeatedly is a classic float accumulation trap"""

        for _ in range(300):
            expense_factory("0.01")
        revenue_factory("3.00")

        summary = finance.summarize(db)

        assert summary.total_expenses == D("3.00")
        assert summary.net_profit == D("0.00")


# --------------------------------------------------------------------------
# margin
# --------------------------------------------------------------------------


class TestMargin:
    def test_margin_is_net_over_revenue(self, db, expense_factory, revenue_factory):
        revenue_factory("1000.00")
        expense_factory("250.00")

        assert finance.summarize(db).margin == D("0.7500")

    def test_margin_of_a_loss_is_negative(self, db, expense_factory, revenue_factory):
        revenue_factory("1000.00")
        expense_factory("1500.00")

        summary = finance.summarize(db)

        assert summary.margin == D("-0.5000")
        assert summary.is_loss

    def test_margin_is_none_when_there_is_no_revenue(self, db, expense_factory):
        """
        net/revenue with revenue at zero has no meaningful answer, so the app
        renders "-" rather than a divide-by-zero or a misleading 0%.
        """

        expense_factory("500.00")

        assert finance.summarize(db).margin is None

    def test_margin_is_none_on_an_empty_ledger(self, db):
        assert finance.summarize(db).margin is None


# --------------------------------------------------------------------------
# date range filtering
# --------------------------------------------------------------------------


class TestDateRange:
    def test_filters_by_inclusive_start(self, db, expense_factory):
        expense_factory("100.00", on=YESTERDAY)
        expense_factory("200.00", on=TODAY)

        summary = finance.summarize(db, start=TODAY)

        assert summary.total_expenses == D("200.00")
        assert summary.expense_count == 1

    def test_filters_by_inclusive_end(self, db, expense_factory):
        expense_factory("100.00", on=YESTERDAY)
        expense_factory("200.00", on=TODAY)

        summary = finance.summarize(db, end=YESTERDAY)

        assert summary.total_expenses == D("100.00")

    def test_filters_both_ends(self, db, expense_factory):
        expense_factory("100.00", on=TODAY - timedelta(days=10))
        expense_factory("200.00", on=TODAY - timedelta(days=5))
        expense_factory("300.00", on=TODAY)

        summary = finance.summarize(
            db, start=TODAY - timedelta(days=7), end=TODAY - timedelta(days=3)
        )

        assert summary.total_expenses == D("200.00")

    def test_single_day_window_is_inclusive_at_both_ends(self, db, expense_factory):
        expense_factory("50.00", on=TODAY)
        expense_factory("60.00", on=TODAY - timedelta(days=1))

        summary = finance.summarize(db, start=TODAY, end=TODAY)

        assert summary.total_expenses == D("50.00")

    def test_range_with_no_records_reads_as_zero(self, db, expense_factory):
        expense_factory("500.00", on=LAST_MONTH)

        summary = finance.summarize(
            db, start=TODAY - timedelta(days=3), end=TODAY
        )

        assert summary.total_expenses == D("0.00")
        assert summary.net_profit == D("0.00")

    def test_range_applies_to_both_ledgers(self, db, expense_factory, revenue_factory):
        revenue_factory("900.00", on=YESTERDAY)
        revenue_factory("100.00", on=LAST_MONTH)
        expense_factory("100.00", on=YESTERDAY)
        expense_factory("800.00", on=LAST_MONTH)

        period = finance.summarize(db, start=YESTERDAY, end=TODAY)

        assert period.total_revenue == D("900.00")
        assert period.total_expenses == D("100.00")
        assert period.net_profit == D("800.00")

    def test_period_profit_can_differ_in_sign_from_all_time(self, db, expense_factory, revenue_factory):
        """
        a farm can be profitable overall while the selected month is a loss, so
        the filter must not just re-report the all-time figure.
        """

        revenue_factory("10000.00", on=LAST_MONTH)
        expense_factory("9000.00", on=LAST_MONTH)
        expense_factory("500.00", on=TODAY)

        all_time = finance.summarize(db)
        today_only = finance.summarize(db, start=TODAY, end=TODAY)

        assert all_time.net_profit == D("500.00")
        assert today_only.net_profit == D("-500.00")
        assert today_only.is_loss


class TestParseDateRange:
    def test_empty_input_means_all_time(self):
        start, end, errors = finance.parse_date_range("", "")

        assert start is None and end is None and errors == {}

    def test_none_input_means_all_time(self):
        start, end, errors = finance.parse_date_range(None, None)

        assert start is None and end is None and errors == {}

    def test_valid_range(self):
        start, end, errors = finance.parse_date_range("2026-01-01", "2026-01-31")

        assert start == date(2026, 1, 1)
        assert end == date(2026, 1, 31)
        assert errors == {}

    def test_whitespace_is_tolerated(self):
        start, _, _ = finance.parse_date_range(" 2026-01-01 ", "")

        assert start == date(2026, 1, 1)

    @pytest.mark.parametrize("bad", ["not-a-date", "2026-13-01", "01/02/2026", "2026-01-32"])
    def test_malformed_start_is_reported(self, bad):
        start, _, errors = finance.parse_date_range(bad, "")

        assert start is None
        assert "start" in errors

    @pytest.mark.parametrize("bad", ["not-a-date", "2026-13-01", "31-01-2026"])
    def test_malformed_end_is_reported(self, bad):
        _, end, errors = finance.parse_date_range("", bad)

        assert end is None
        assert "end" in errors

    def test_inverted_range_is_rejected(self):
        """
        a start after the end would silently produce an empty ledger, which
        looks like data loss to the user, so it is reported instead.
        """

        start, end, errors = finance.parse_date_range("2026-02-01", "2026-01-01")

        assert start == date(2026, 2, 1)
        assert end == date(2026, 1, 1)
        assert "end" in errors
        assert "on or after" in errors["end"]

    def test_same_day_start_and_end_is_allowed(self):
        _, _, errors = finance.parse_date_range("2026-01-01", "2026-01-01")

        assert errors == {}


# --------------------------------------------------------------------------
# expense breakdown
# --------------------------------------------------------------------------


class TestExpensesByCategory:
    def test_empty_ledger_still_lists_every_category_at_zero(self, db):
        items = finance.expenses_by_category(db)

        assert len(items) == len(list(ExpenseCategory))
        assert all(item.total == D("0.00") for item in items)
        assert all(item.share == 0.0 for item in items)

    def test_totals_group_by_category(self, db, expense_factory):
        expense_factory("100.00", category=ExpenseCategory.FEED)
        expense_factory("50.00", category=ExpenseCategory.FEED)
        expense_factory("30.00", category=ExpenseCategory.MEDICAL)

        items = {i.key: i for i in finance.expenses_by_category(db)}

        assert items["feed"].total == D("150.00")
        assert items["feed"].count == 2
        assert items["medical"].total == D("30.00")
        assert items["medical"].count == 1

    def test_sorted_largest_first(self, db, expense_factory):
        expense_factory("10.00", category=ExpenseCategory.LABOR)
        expense_factory("900.00", category=ExpenseCategory.FEED)
        expense_factory("50.00", category=ExpenseCategory.UTILITIES)

        items = finance.expenses_by_category(db)

        assert [i.key for i in items[:3]] == ["feed", "utilities", "labor"]

    def test_shares_sum_to_one(self, db, expense_factory):
        expense_factory("250.00", category=ExpenseCategory.FEED)
        expense_factory("150.00", category=ExpenseCategory.MEDICAL)
        expense_factory("100.00", category=ExpenseCategory.LABOR)

        items = finance.expenses_by_category(db)
        total_share = sum(i.share for i in items if i.total > 0)

        assert total_share == pytest.approx(1.0)

    def test_share_of_a_single_category_is_one(self, db, expense_factory):
        expense_factory("500.00", category=ExpenseCategory.FEED)

        feed = next(i for i in finance.expenses_by_category(db) if i.key == "feed")

        assert feed.share == pytest.approx(1.0)

    def test_respects_the_date_range(self, db, expense_factory):
        expense_factory("100.00", category=ExpenseCategory.FEED, on=YESTERDAY)
        expense_factory("900.00", category=ExpenseCategory.FEED, on=LAST_MONTH)

        items = {i.key: i for i in finance.expenses_by_category(db, start=YESTERDAY)}

        assert items["feed"].total == D("100.00")

    def test_labels_are_human_readable(self, db, expense_factory):
        expense_factory("100.00", category=ExpenseCategory.MEDICAL)

        medical = next(i for i in finance.expenses_by_category(db) if i.key == "medical")

        assert medical.label == "Veterinary / Medication"


# --------------------------------------------------------------------------
# revenue breakdown
# --------------------------------------------------------------------------


class TestRevenueBySource:
    def test_empty_ledger_lists_every_source_at_zero(self, db):
        items = finance.revenue_by_source(db)

        assert len(items) == len(list(RevenueSource))
        assert all(item.total == D("0.00") for item in items)

    def test_totals_group_by_source(self, db, revenue_factory):
        revenue_factory("1000.00", source=RevenueSource.LIVE_ANIMAL)
        revenue_factory("2000.00", source=RevenueSource.BREEDING_STOCK)
        revenue_factory("500.00", source=RevenueSource.MANURE)

        items = {i.key: i for i in finance.revenue_by_source(db)}

        assert items["live_animal"].total == D("1000.00")
        assert items["breeding_stock"].total == D("2000.00")
        assert items["manure"].total == D("500.00")

    def test_shares_sum_to_one(self, db, revenue_factory):
        revenue_factory("300.00")
        revenue_factory("100.00", source=RevenueSource.MANURE)

        items = finance.revenue_by_source(db)

        assert sum(i.share for i in items) == pytest.approx(1.0)

    def test_labels_are_human_readable(self, db, revenue_factory):
        revenue_factory("100.00", source=RevenueSource.LIVE_ANIMAL)

        live = next(i for i in finance.revenue_by_source(db) if i.key == "live_animal")

        assert live.label == "Live Animal Sale"


# --------------------------------------------------------------------------
# monthly series
# --------------------------------------------------------------------------


class TestMonthlySeries:
    def test_emits_exactly_the_requested_month_count(self, db):
        series = finance.monthly_series(db, months=12)

        assert len(series) == 12

    def test_all_zero_on_an_empty_ledger(self, db):
        series = finance.monthly_series(db, months=6)

        assert all(p.revenue == D("0.00") for p in series)
        assert all(p.expenses == D("0.00") for p in series)
        assert all(p.net == D("0.00") for p in series)

    def test_runs_oldest_first_and_ends_in_the_current_month(self, db):
        series = finance.monthly_series(db, months=6, end=TODAY)

        assert series[-1].year == TODAY.year
        assert series[-1].month == TODAY.month
        assert series[0].year * 12 + series[0].month < series[-1].year * 12 + series[-1].month

    def test_buckets_amounts_into_the_right_month(self, db, expense_factory):
        this_month = TODAY.replace(day=1)
        expense_factory("100.00", on=this_month)
        expense_factory("200.00", on=this_month - timedelta(days=35))

        series = finance.monthly_series(db, months=4, end=TODAY)
        by_key = {p.key: p for p in series}

        assert by_key[this_month.strftime("%Y-%m")].expenses == D("100.00")
        assert by_key[(this_month - timedelta(days=35)).strftime("%Y-%m")].expenses == D("200.00")

    def test_monthly_net_is_revenue_minus_expenses(self, db, expense_factory, revenue_factory):
        revenue_factory("3000.00", on=TODAY.replace(day=2))
        expense_factory("1200.00", on=TODAY.replace(day=2))

        point = finance.monthly_series(db, months=1, end=TODAY)[0]

        assert point.revenue == D("3000.00")
        assert point.expenses == D("1200.00")
        assert point.net == D("1800.00")

    def test_records_outside_the_window_are_ignored(self, db, expense_factory):
        expense_factory("500.00", on=TODAY - timedelta(days=400))

        series = finance.monthly_series(db, months=3, end=TODAY)

        assert all(p.expenses == D("0.00") for p in series)

    def test_empty_months_are_still_present(self, db, expense_factory):
        expense_factory("100.00", on=TODAY)

        series = finance.monthly_series(db, months=4, end=TODAY)

        assert len(series) == 4
        assert sum(1 for p in series if p.expenses > 0) == 1

    def test_keys_and_labels_are_well_formed(self, db):
        point = finance.monthly_series(db, months=1, end=date(2026, 3, 15))[0]

        assert point.key == "2026-03"
        assert point.label == "Mar 2026"
        assert point.short_label == "Mar"

    def test_rejects_a_zero_or_negative_month_count(self, db):
        with pytest.raises(ValueError, match="at least 1"):
            finance.monthly_series(db, months=0)

    def test_year_boundary_is_handled(self, db):
        """a window straddling new year must not wrap or skip a month"""

        series = finance.monthly_series(db, months=4, end=date(2026, 2, 10))

        assert [p.key for p in series] == [
            "2025-11",
            "2025-12",
            "2026-01",
            "2026-02",
        ]


class TestMonthlyTotals:
    def test_only_the_current_month(self, db, expense_factory, revenue_factory):
        revenue_factory("900.00", on=TODAY.replace(day=1))
        expense_factory("400.00", on=TODAY.replace(day=1))
        expense_factory("7000.00", on=LAST_MONTH)

        revenue, expenses, net = finance.monthly_totals(db)

        assert revenue == D("900.00")
        assert expenses == D("400.00")
        assert net == D("500.00")

    def test_all_zero_when_nothing_happened_this_month(self, db, expense_factory):
        expense_factory("7000.00", on=LAST_MONTH)

        revenue, expenses, net = finance.monthly_totals(db)

        assert (revenue, expenses, net) == (D("0.00"), D("0.00"), D("0.00"))


# --------------------------------------------------------------------------
# unified ledger
# --------------------------------------------------------------------------


class TestRecentTransactions:
    def test_merges_both_ledgers_newest_first(self, db, expense_factory, revenue_factory):
        expense_factory("100.00", on=TODAY - timedelta(days=3))
        revenue_factory("200.00", on=TODAY)
        expense_factory("50.00", on=YESTERDAY)

        ledger = finance.recent_transactions(db)

        assert [t.date for t in ledger] == [TODAY, YESTERDAY, TODAY - timedelta(days=3)]
        assert [t.kind for t in ledger] == ["revenue", "expense", "expense"]

    def test_signed_amount_flips_the_sign_for_expenses(self, db, expense_factory, revenue_factory):
        revenue_factory("200.00", on=TODAY)
        expense_factory("50.00", on=TODAY - timedelta(days=1))

        by_kind = {t.kind: t for t in finance.recent_transactions(db)}

        assert by_kind["revenue"].signed_amount == D("200.00")
        assert by_kind["expense"].signed_amount == D("-50.00")

    def test_respects_the_limit(self, db, expense_factory, revenue_factory):
        for i in range(10):
            expense_factory("10.00", on=TODAY - timedelta(days=i))

        assert len(finance.recent_transactions(db, limit=4)) == 4

    def test_carries_label_buyer_and_description(self, db, revenue_factory):
        revenue_factory(
            "45000.00",
            source=RevenueSource.BREEDING_STOCK,
            buyer="Ngugi Farm",
            description="Bred gilt",
        )

        entry = finance.recent_transactions(db)[0]

        assert entry.label == "Breeding Stock"
        assert entry.counterparty == "Ngugi Farm"
        assert entry.description == "Bred gilt"

    def test_animal_tag_is_the_counterparty_for_an_expense(self, db, animal_factory, expense_factory):
        animal_id = animal_factory(tag_number="PIG-042", name="Brutus")
        expense_factory("120.00", animal_id=animal_id)

        entry = finance.recent_transactions(db)[0]

        assert entry.kind == "expense"
        assert entry.counterparty == "PIG-042"

    def test_empty_ledger(self, db):
        assert finance.recent_transactions(db) == []


# --------------------------------------------------------------------------
# money type helpers
# --------------------------------------------------------------------------


class TestMoneyHelpers:
    @pytest.mark.parametrize(
        "value,expected",
        [
            ("10", D("10.00")),
            ("10.5", D("10.50")),
            ("10.555", D("10.56")),  # ROUND_HALF_UP
            (10, D("10.00")),
            (10.5, D("10.50")),
            ("0.005", D("0.01")),
            ("  42.42  ", D("42.42")),
        ],
    )
    def test_to_decimal_quantises_to_two_places(self, value, expected):
        assert to_decimal(value) == expected

    def test_to_decimal_avoids_float_representation_error(self):
        # Decimal(0.1) is 0.1000000000000000055511151231257827...
        assert to_decimal(0.1) == D("0.10")

    def test_to_decimal_preserves_a_high_precision_input(self):
        assert to_decimal("0.07") == D("0.07")

    @pytest.mark.parametrize("bad", ["abc", None, "", [1]])
    def test_to_decimal_rejects_nonsense(self, bad):
        with pytest.raises((ValueError, TypeError)):
            to_decimal(bad)

    @pytest.mark.parametrize(
        "value,expected",
        [
            (D("0.00"), "0.00"),
            (D("1234.5"), "1,234.50"),
            (D("1000000"), "1,000,000.00"),
            (D("-250.75"), "-250.75"),
        ],
    )
    def test_money_str_formats_with_thousands_separators(self, value, expected):
        assert money_str(value) == expected

    def test_round_trip_through_the_database_is_exact(self, db, expense_factory, revenue_factory):
        """
        the Money type stores currency as text on sqlite and DECIMAL on MariaDB;
        either way the value that comes back out must be byte-identical.
        """

        expense_factory("12345.67")
        revenue_factory("0.99")

        summary = finance.summarize(db)

        assert summary.total_expenses == D("12345.67")
        assert summary.total_revenue == D("0.99")
        # spending far more than was earned, so the position is a loss
        assert summary.net_profit == D("0.99") - D("12345.67")
        assert summary.net_profit == D("-12344.68")
