#!/usr/bin/env python3
"""
create the first accounts and, optionally, a year of demo financial data.

usage:
    python scripts/seed.py              # just the users
    python scripts/seed.py --demo       # users + sample animals/ledger
    python scripts/seed.py --reset      # wipe the existing tables first

credentials come from settings (SEED_ADMIN_USERNAME / SEED_ADMIN_PASSWORD and
friends, overridable in .env) so they can be changed without touching code.
the password you get out of this is printed once at the end - it is never
logged, and it is only ever stored as a bcrypt hash.

running this twice is safe: existing accounts are left alone unless --reset.
"""

import argparse
import asyncio
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.database.config import AsyncSessionLocal, Base, engine
from src.database.models import (
    Animal,
    Expense,
    Revenue,
    User,
    WeightLog,
)
from src.schemas.animals import AnimalSex, AnimalStatus
from src.schemas.financials import ExpenseCategory, RevenueSource
from src.schemas.users import UserRole
from src.utils.passwords import hash_password


async def ensure_user(
    db: AsyncSession,
    username: str,
    email: str,
    password: str,
    role: UserRole,
) -> tuple[User, bool]:
    """fetch or create a user. returns (user, created)."""

    existing = (
        await db.execute(select(User).where(User.username == username))
    ).scalar_one_or_none()
    if existing:
        return existing, False

    user = User(
        username=username,
        email=email,
        hashed_password=hash_password(password),
        role=role,
    )
    db.add(user)
    await db.flush()
    return user, True


async def seed_demo_data(db: AsyncSession, owner: User) -> None:
    """a plausible year of farm activity, so the dashboard is not empty."""

    existing = await db.execute(
        select(Animal.id).where(Animal.owner_id == owner.id).limit(1)
    )
    if existing.first():
        print("  animals already present, skipping demo data")
        return

    today = date.today()

    herd = [
        (
            "PIG-001",
            "Bacon",
            "Large White",
            AnimalSex.MALE,
            210,
            92.0,
            AnimalStatus.ACTIVE,
            "Pen A",
        ),
        (
            "PIG-002",
            "Clementine",
            "Large White",
            AnimalSex.FEMALE,
            195,
            88.5,
            AnimalStatus.ACTIVE,
            "Pen A",
        ),
        (
            "PIG-003",
            "Rex",
            "Duroc",
            AnimalSex.MALE,
            160,
            78.0,
            AnimalStatus.ACTIVE,
            "Pen B",
        ),
        (
            "PIG-004",
            "Mama",
            "Landrace",
            AnimalSex.FEMALE,
            320,
            145.0,
            AnimalStatus.ACTIVE,
            "Pen B",
        ),
        (
            "PIG-005",
            "Spot",
            "Duroc",
            AnimalSex.FEMALE,
            120,
            61.0,
            AnimalStatus.ACTIVE,
            "Pen C",
        ),
        (
            "PIG-006",
            "Bandit",
            "Large White",
            AnimalSex.MALE,
            240,
            105.0,
            AnimalStatus.ACTIVE,
            "Pen C",
        ),
        (
            "PIG-007",
            "Old Faithful",
            "Landrace",
            AnimalSex.FEMALE,
            420,
            168.0,
            AnimalStatus.SOLD,
            "Pen B",
        ),
    ]

    animals: list[Animal] = []
    for tag, name, breed, sex, age_days, weight, status, pen in herd:
        animal = Animal(
            owner_id=owner.id,
            tag_number=tag,
            name=name,
            breed=breed,
            sex=sex,
            birth_date=today - timedelta(days=age_days),
            acquisition_date=today - timedelta(days=age_days + 3),
            source="bred on farm" if age_days > 180 else "bought from Mr Otieno",
            pen=pen,
            status=status,
            current_weight=weight,
        )
        db.add(animal)
        animals.append(animal)
    await db.flush()

    # three weighings per active animal, 30 days apart, to give ADG something
    # real to compute
    for animal in animals:
        if animal.status != AnimalStatus.ACTIVE:
            continue
        start = animal.current_weight * 0.82
        for step in range(3):
            db.add(
                WeightLog(
                    animal_id=animal.id,
                    recorded_on=today - timedelta(days=60 - step * 30),
                    weight_kg=round(
                        start + (animal.current_weight - start) * (step + 1) / 3, 1
                    ),
                )
            )

    # monthly operating costs
    monthly_expenses = [
        (ExpenseCategory.FEED, "1200.00", "Grower and finisher ration"),
        (ExpenseCategory.MEDICAL, "180.50", "Vaccination and deworming"),
        (ExpenseCategory.LABOR, "750.00", "Casual labour, 2 workers"),
        (ExpenseCategory.UTILITIES, "240.00", "Electricity and water"),
        (ExpenseCategory.MAINTENANCE, "95.00", "Pen repairs and servicing"),
    ]

    for months_ago in range(11, -1, -1):
        month_date = today.replace(day=1) - timedelta(days=months_ago * 30)
        month_date = month_date.replace(day=min(15, month_date.day))

        for category, amount, note in monthly_expenses:
            db.add(
                Expense(
                    owner_id=owner.id,
                    date=month_date,
                    category=category,
                    amount=Decimal(amount),
                    description=note,
                )
            )

    # a handful of sales
    sales = [
        (
            60,
            RevenueSource.LIVE_ANIMAL,
            "45000.00",
            "Kijani Butchery",
            animals[6],
            "Bacon carcass, 112 kg",
        ),
        (
            95,
            RevenueSource.LIVE_ANIMAL,
            "52000.00",
            "Jamie's Meats",
            None,
            "Two cull sows",
        ),
        (
            150,
            RevenueSource.BREEDING_STOCK,
            "85000.00",
            "Ngugi Farm",
            None,
            "Bred gilt, 7 months",
        ),
        (
            210,
            RevenueSource.MANURE,
            "4500.00",
            "Horticulture Co-op",
            None,
            "Two truck loads",
        ),
        (300, RevenueSource.CARCASS, "38000.00", "Local butcher", None, "Sow carcass"),
    ]

    for days_ago, source, amount, buyer, animal, note in sales:
        db.add(
            Revenue(
                owner_id=owner.id,
                date=today - timedelta(days=days_ago),
                source=source,
                amount=Decimal(amount),
                buyer=buyer,
                description=note,
                animal_id=animal.id if animal else None,
            )
        )

    await db.flush()
    print(
        f"  added {len(animals)} animals, 3 weighings each, 55 expenses, 5 revenue entries"
    )


async def main() -> int:
    parser = argparse.ArgumentParser(description="seed the database")
    parser.add_argument(
        "--demo", action="store_true", help="also add sample animals and ledger data"
    )
    parser.add_argument(
        "--reset", action="store_true", help="drop existing tables first"
    )
    args = parser.parse_args()

    settings = get_settings()

    print(f"database: {settings.database_url}")

    if args.reset:
        print("  dropping all tables")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("tables ready")

    created: list[tuple[str, str, UserRole]] = []

    try:
        async with AsyncSessionLocal() as db:
            admin, made = await ensure_user(
                db,
                settings.seed_admin_username,
                settings.seed_admin_email,
                settings.seed_admin_password,
                UserRole.ADMIN,
            )
            # farmer, made_farmer = await ensure_user(
            #     db,
            #     settings.seed_farmer_username,
            #     settings.seed_farmer_email,
            #     settings.seed_farmer_password,
            #     UserRole.FARMER,
            # )

            if made:
                created.append(
                    (admin.username, settings.seed_admin_password, admin.role)
                )
            # if made_farmer:
            #     created.append(
            #         (farmer.username, settings.seed_farmer_password, farmer.role)
            #     )

            if args.demo:
                await seed_demo_data(db, admin)

            await db.commit()

            counts = {
                "users": (await db.execute(select(User))).scalars().all(),
                "animals": (await db.execute(select(Animal))).scalars().all(),
                "expenses": (await db.execute(select(Expense))).scalars().all(),
                "revenues": (await db.execute(select(Revenue))).scalars().all(),
            }
    finally:
        await engine.dispose()

    print()
    for label, rows in counts.items():
        print(f"  {label:<9} {len(rows)}")
    print()

    if created:
        print("accounts created:")
        for username, password, role in created:
            print(f"  {username:<10} {password:<14} ({role.value})")
        print()
        print("NOTE: these are the default development passwords.")
        print("      change them before deploying anywhere real.")
    else:
        print("no new accounts created (they already existed)")

    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
