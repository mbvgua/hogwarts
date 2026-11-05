"""
the profit/loss engine.

every figure the application shows about money comes from this module, and all
of it is computed with Decimal arithmetic rather than SQL SUM() on floats, so
the numbers are exact.

the aggregation deliberately happens in python rather than in SQL. two reasons:
    1. on sqlite the currency columns are stored as text, and SUM() over text
       silently coerces to float, reintroducing the rounding error the Money
       type exists to avoid;
    2. it gives one implementation that behaves identically on sqlite and
       MariaDB, which keeps the tests meaningful across both backends.

the volume involved in a pig farm's ledger is small enough that pulling the
filtered rows and folding them in python is comfortably fast.

core definition used throughout:

    net profit = total revenue - total expenses

a negative net profit is a loss. "margin" is net profit expressed as a
percentage of revenue, and is None (rendered as "-") when there is no revenue,
because dividing by zero has no meaningful answer.
"""

import calendar
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.database.models import Expense, Revenue
from src.schemas.financials import ExpenseCategory, RevenueSource

ZERO = Decimal("0.00")


@dataclass(frozen=True)
class FinancialSummary:
    """the headline money in / money out / net position."""

    total_revenue: Decimal = ZERO
    total_expenses: Decimal = ZERO
    net_profit: Decimal = ZERO
    #: net profit as a fraction of revenue, or None when revenue is zero
    margin: Decimal | None = None
    revenue_count: int = 0
    expense_count: int = 0

    @property
    def is_profit(self) -> bool:
        return self.net_profit > 0

    @property
    def is_loss(self) -> bool:
        return self.net_profit < 0

    @property
    def break_even(self) -> bool:
        return self.net_profit == 0

    @property
    def label(self) -> str:
        if self.is_profit:
            return "Profit"
        if self.is_loss:
            return "Loss"
        return "Break-even"


@dataclass(frozen=True)
class BreakdownItem:
    """one row of an expense-by-category or revenue-by-source breakdown."""

    key: str
    label: str
    total: Decimal
    count: int
    #: share of the overall total for this breakdown, as a fraction (0.0 - 1.0)
    share: float = 0.0


@dataclass(frozen=True)
class MonthPoint:
    """one bar of the monthly revenue vs expense chart."""

    year: int
    month: int
    revenue: Decimal = ZERO
    expenses: Decimal = ZERO

    @property
    def net(self) -> Decimal:
        return self.revenue - self.expenses

    @property
    def key(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"

    @property
    def label(self) -> str:
        return f"{calendar.month_abbr[self.month]} {self.year}"

    @property
    def short_label(self) -> str:
        return calendar.month_abbr[self.month]


@dataclass(frozen=True)
class Transaction:
    """
    a unified view over both tables, newest first, so the dashboard can show a
    single "recent activity" ledger instead of two disconnected lists.
    """

    date: date
    kind: str  # "revenue" | "expense"
    label: str
    amount: Decimal
    counterparty: str | None = None
    description: str | None = None
    record_id: int = 0

    @property
    def signed_amount(self) -> Decimal:
        """revenue positive, expense negative, for display in one column."""

        return self.amount if self.kind == "revenue" else -self.amount


# --------------------------------------------------------------------------
# query helpers
# --------------------------------------------------------------------------


def _in_range(
    query, model, start: date | None, end: date | None
):  # noqa: ANN001, ANN201
    """apply an optional inclusive date window to a select() statement."""

    if start is not None:
        query = query.where(model.date >= start)
    if end is not None:
        query = query.where(model.date <= end)

    return query


async def _fetch_expenses(
    db: AsyncSession,
    owner_id: UUID | None,
    start: date | None = None,
    end: date | None = None,
) -> list[Expense]:
    stmt = select(Expense).options(selectinload(Expense.animal))
    if owner_id is not None:
        stmt = stmt.where(Expense.owner_id == owner_id)

    stmt = _in_range(
        stmt.order_by(Expense.date.desc(), Expense.id.desc()), Expense, start, end
    )
    data = await db.execute(stmt)
    return list(data.scalars())


async def _fetch_revenues(
    db: AsyncSession,
    owner_id: UUID | None,
    start: date | None = None,
    end: date | None = None,
) -> list[Revenue]:
    stmt = select(Revenue).options(selectinload(Revenue.animal))
    if owner_id is not None:
        stmt = stmt.where(Revenue.owner_id == owner_id)

    stmt = _in_range(
        stmt.order_by(Revenue.date.desc(), Revenue.id.desc()), Revenue, start, end
    )
    data = await db.execute(stmt)
    return list(data.scalars())


def _margin(net: Decimal, revenue: Decimal) -> Decimal | None:
    """net profit as a fraction of revenue; None when there is no revenue."""

    if revenue == 0:
        return None

    return (net / revenue).quantize(Decimal("0.0001"))


async def list_expenses(
    db: AsyncSession,
    owner_id: UUID | None,
    start: date | None = None,
    end: date | None = None,
    limit: int | None = None,
) -> list[Expense]:
    """expenses for the window, newest first. "limit" caps the result set."""

    rows = await _fetch_expenses(db, owner_id, start, end)
    return rows[:limit] if limit else rows


async def list_revenues(
    db: AsyncSession,
    owner_id: UUID | None,
    start: date | None = None,
    end: date | None = None,
    limit: int | None = None,
) -> list[Revenue]:
    """revenues for the window, newest first. "limit" caps the result set."""

    rows = await _fetch_revenues(db, owner_id, start, end)
    return rows[:limit] if limit else rows


# --------------------------------------------------------------------------
# public API
# --------------------------------------------------------------------------


async def summarize(
    db: AsyncSession,
    owner_id: UUID | None,
    start: date | None = None,
    end: date | None = None,
) -> FinancialSummary:
    """
    the headline totals for the given (inclusive) date window, defaulting to all
    time. this is the single definition of profit used by every view.

    "owner_id" scopes the ledger to one user; None means every user and is only
    ever passed for an admin.
    """

    revenues = await _fetch_revenues(db, owner_id, start, end)
    expenses = await _fetch_expenses(db, owner_id, start, end)

    total_revenue = sum((r.amount for r in revenues), ZERO)
    total_expenses = sum((e.amount for e in expenses), ZERO)
    net = total_revenue - total_expenses

    return FinancialSummary(
        total_revenue=total_revenue,
        total_expenses=total_expenses,
        net_profit=net,
        margin=_margin(net, total_revenue),
        revenue_count=len(revenues),
        expense_count=len(expenses),
    )


async def expenses_by_category(
    db: AsyncSession,
    owner_id: UUID | None,
    start: date | None = None,
    end: date | None = None,
) -> list[BreakdownItem]:
    """
    spend per category, largest first. every category in the enum is included
    even at zero so the chart keeps a stable shape over time.
    """

    expenses = await _fetch_expenses(db, owner_id, start, end)

    totals: dict[ExpenseCategory, Decimal] = {c: ZERO for c in ExpenseCategory}
    counts: dict[ExpenseCategory, int] = {c: 0 for c in ExpenseCategory}

    for expense in expenses:
        totals[expense.category] = totals[expense.category] + expense.amount
        counts[expense.category] += 1

    grand_total = sum(totals.values(), ZERO)

    items = [
        BreakdownItem(
            key=category.value,
            label=category.label,
            total=total,
            count=counts[category],
            share=float(total / grand_total) if grand_total > 0 else 0.0,
        )
        for category, total in totals.items()
    ]

    return sorted(items, key=lambda i: i.total, reverse=True)


async def revenue_by_source(
    db: AsyncSession,
    owner_id: UUID | None,
    start: date | None = None,
    end: date | None = None,
) -> list[BreakdownItem]:
    """income per source, largest first."""

    revenues = await _fetch_revenues(db, owner_id, start, end)

    totals: dict[RevenueSource, Decimal] = {s: ZERO for s in RevenueSource}
    counts: dict[RevenueSource, int] = {s: 0 for s in RevenueSource}

    for revenue in revenues:
        totals[revenue.source] = totals[revenue.source] + revenue.amount
        counts[revenue.source] += 1

    grand_total = sum(totals.values(), ZERO)

    items = [
        BreakdownItem(
            key=source.value,
            label=source.label,
            total=total,
            count=counts[source],
            share=float(total / grand_total) if grand_total > 0 else 0.0,
        )
        for source, total in totals.items()
    ]

    return sorted(items, key=lambda i: i.total, reverse=True)


def _month_index(year: int, month: int) -> int:
    """
    convert a (year, 1-based month) pair into a single sortable integer.

    month arithmetic done with divmod on a 1-based month is an off-by-one trap:
    year*12 + month leaves December indistinguishable from the following
    January. subtracting 1 here keeps every index unambiguous.
    """

    return year * 12 + (month - 1)


def _month_from_index(index: int) -> tuple[int, int]:
    """inverse of _month_index: back to a (year, 1-based month) pair."""

    year, month_zero_based = divmod(index, 12)

    return year, month_zero_based + 1


async def monthly_series(
    db: AsyncSession,
    owner_id: UUID | None,
    months: int = 12,
    end: date | None = None,
) -> list[MonthPoint]:
    """
    revenue vs expenses for the last "months" calendar months, oldest first.

    months with no activity are still emitted (as zeroes) so the chart's x axis
    does not silently skip time.
    """

    if months < 1:
        raise ValueError("months must be at least 1")

    end = end or date.today()

    # walk back to the first day of the month "months - 1" months ago
    last_index = _month_index(end.year, end.month)
    first_index = last_index - (months - 1)
    first_year, first_month = _month_from_index(first_index)
    first = date(first_year, first_month, 1)

    buckets: dict[tuple[int, int], MonthPoint] = {}
    for offset in range(months):
        year, month = _month_from_index(first_index + offset)
        buckets[(year, month)] = MonthPoint(year=year, month=month)

    for expense in await _fetch_expenses(db, owner_id, first, end):
        key = (expense.date.year, expense.date.month)
        if key in buckets:
            point = buckets[key]
            buckets[key] = MonthPoint(
                year=point.year,
                month=point.month,
                revenue=point.revenue,
                expenses=point.expenses + expense.amount,
            )

    for revenue in await _fetch_revenues(db, owner_id, first, end):
        key = (revenue.date.year, revenue.date.month)
        if key in buckets:
            point = buckets[key]
            buckets[key] = MonthPoint(
                year=point.year,
                month=point.month,
                revenue=point.revenue + revenue.amount,
                expenses=point.expenses,
            )

    return [buckets[key] for key in sorted(buckets)]


async def monthly_totals(
    db: AsyncSession, owner_id: UUID | None, end: date | None = None
) -> tuple[Decimal, Decimal, Decimal]:
    """(revenue, expenses, net) for the current calendar month."""

    end = end or date.today()
    start = end.replace(day=1)
    period = await summarize(db, owner_id, start=start, end=end)

    return period.total_revenue, period.total_expenses, period.net_profit


async def recent_transactions(
    db: AsyncSession, owner_id: UUID | None, limit: int = 10
) -> list[Transaction]:
    """the newest entries from both ledgers, merged into one chronological list."""

    revenues = (await _fetch_revenues(db, owner_id))[:limit]
    expenses = (await _fetch_expenses(db, owner_id))[:limit]

    transactions = [
        Transaction(
            date=r.date,
            kind="revenue",
            label=r.source.label,
            amount=r.amount,
            counterparty=r.buyer,
            description=r.description,
            record_id=r.id,
        )
        for r in revenues
    ] + [
        Transaction(
            date=e.date,
            kind="expense",
            label=e.category.label,
            amount=e.amount,
            counterparty=e.animal.tag_number if e.animal else None,
            description=e.description,
            record_id=e.id,
        )
        for e in expenses
    ]

    # newest first; record id breaks ties between same-day entries
    transactions.sort(key=lambda t: (t.date, t.record_id), reverse=True)

    return transactions[:limit]


def parse_date_range(
    start_raw: str | None, end_raw: str | None
) -> tuple[date | None, date | None, dict[str, str]]:
    """
    turn the two date inputs on the financials filter into a validated window.

    returns (start, end, errors). an inverted range is rejected rather than
    silently returning an empty ledger, which would look like data loss.
    """

    errors: dict[str, str] = {}
    start: date | None = None
    end: date | None = None

    if start_raw and start_raw.strip():
        try:
            start = date.fromisoformat(start_raw.strip())
        except ValueError:
            errors["start"] = "Start date is not valid"

    if end_raw and end_raw.strip():
        try:
            end = date.fromisoformat(end_raw.strip())
        except ValueError:
            errors["end"] = "End date is not valid"

    if start and end and start > end:
        errors["end"] = "End date must be on or after the start date"

    return start, end, errors
