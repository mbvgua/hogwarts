"""
animal domain logic: weight logging and growth (ADG) calculation.

average daily gain is the metric a pig farmer actually watches - it tells you
whether an animal is converting feed into weight efficiently. it is derived at
read time from the previous weighing rather than stored, so correcting a past
entry automatically corrects the gains computed after it.
"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.models import Animal, WeightLog
from src.schemas.animals import AnimalStatus
from src.services.access import is_owned_by


@dataclass(frozen=True)
class WeightEntry:
    """
    a weighing joined with the growth achieved since the previous one.

    "days_elapsed" and "gain_kg" are None/0 for the first log for an animal,
    since there is nothing to compare against.
    """

    log: WeightLog
    #: kilograms gained per day since the previous log, None for the first log
    adg: float | None = None
    #: total kilograms gained since the previous log, None for the first log
    gain_kg: float | None = None
    #: days between this log and the previous one, None for the first log
    days_elapsed: int | None = None

    @property
    def weight_kg(self) -> float:
        return self.log.weight_kg

    @property
    def recorded_on(self) -> date:
        return self.log.recorded_on


async def get_animal(
    db: AsyncSession, animal_id: int, owner_id: UUID | None
) -> Animal | None:
    """
    fetch an animal only if it is inside the caller's data scope.

    a farmer asking for somebody else's id gets None, exactly as if the animal
    did not exist. routes turn that into the same "not found" message, so the
    response does not reveal that the row belongs to another account.
    """

    animal = await db.get(Animal, animal_id)
    if animal is None or not is_owned_by(owner_id, animal.owner_id):
        return None

    return animal


async def weight_history(db: AsyncSession, animal_id: int) -> list[WeightEntry]:
    """
    the animal's weighings, oldest first, each carrying the gain since the one
    before it.

    two weighings recorded on the same day are still returned, but no ADG is
    computed between them because the day divisor would be zero.
    """

    logs = await db.execute(
        select(WeightLog)
        .where(WeightLog.animal_id == animal_id)
        .order_by(WeightLog.recorded_on, WeightLog.id)
    )
    logs = list(logs.scalars())

    entries: list[WeightEntry] = []
    previous: WeightLog | None = None

    for log in logs:
        adg: float | None = None
        gain: float | None = None
        days: int | None = None

        if previous is not None:
            gap = (log.recorded_on - previous.recorded_on).days
            if gap > 0:
                gain = log.weight_kg - previous.weight_kg
                adg = gain / gap
                days = gap

        entries.append(WeightEntry(log=log, adg=adg, gain_kg=gain, days_elapsed=days))
        previous = log

    return entries


async def latest_weight(db: AsyncSession, animal_id: int) -> WeightLog | None:
    """the most recent weighing for an animal, or None if never weighed."""

    data = await db.execute(
        select(WeightLog)
        .where(WeightLog.animal_id == animal_id)
        .order_by(WeightLog.recorded_on.desc(), WeightLog.id.desc())
        .limit(1)
    )
    return data.scalar_one_or_none()


async def refresh_current_weight(db: AsyncSession, animal: Animal) -> float | None:
    """
    recompute and store the denormalised current_weight on the animal row.

    called after any weight log is added or removed so the animals list can show
    a weight without a correlated subquery per row.
    """

    latest = await latest_weight(db, animal.id)
    animal.current_weight = latest.weight_kg if latest else None
    return animal.current_weight


async def count_by_status(
    db: AsyncSession, owner_id: UUID | None
) -> dict[AnimalStatus, int]:
    """headcount per status, including statuses that currently have none."""

    query = select(Animal.status, func.count(Animal.id)).group_by(Animal.status)
    if owner_id is not None:
        query = query.where(Animal.owner_id == owner_id)

    rows = await db.execute(query)
    rows = rows.all()

    counts = dict.fromkeys(AnimalStatus, 0)
    for status, count in rows:
        counts[status] = count

    return counts


async def active_count(db: AsyncSession, owner_id: UUID | None) -> int:
    """number of animals still in the herd."""

    counts = await count_by_status(db, owner_id)

    return counts.get(AnimalStatus.ACTIVE, 0)


async def average_current_weight(
    db: AsyncSession, owner_id: UUID | None
) -> float | None:
    """mean latest weight across active animals, in kg. None if none recorded."""

    query = select(func.avg(Animal.current_weight)).where(
        Animal.status == AnimalStatus.ACTIVE,
        Animal.current_weight.is_not(None),
    )
    if owner_id is not None:
        query = query.where(Animal.owner_id == owner_id)

    value = await db.execute(query)
    value = value.scalar()

    return float(value) if value is not None else None
