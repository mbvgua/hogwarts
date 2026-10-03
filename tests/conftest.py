"""
shared pytest fixtures.

every test gets its own throwaway sqlite database created from scratch, and the
application's "get_db" dependency is overridden to hand out sessions from it.
that means the tests never touch app.db and can run in any order.

the DATABASE_URL is forced before "src.database.config" is imported, because
the engine is built at import time from the settings.
"""

import os
import tempfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

# --- must happen before any src.* import -------------------------------------
# an in-memory-ish file database: shared-cache URI so every connection in the
# pool sees the same data, but still confined to this test session.
_TMP_DB = Path(tempfile.gettempdir()) / "hogwarts_test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB}"
os.environ["SECRET_KEY"] = "test-secret-key-not-for-production"
os.environ.pop("SEED_ADMIN_PASSWORD", None)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from src.config import get_settings  # noqa: E402
from src.database import models as models  # noqa: E402,F401
from src.database.config import Base, get_db  # noqa: E402
from src.database.models import Animal, Expense, Revenue, User, WeightLog  # noqa: E402
from src.schemas.animals import AnimalSex, AnimalStatus  # noqa: E402
from src.schemas.financials import ExpenseCategory, RevenueSource  # noqa: E402
from src.schemas.users import UserRole  # noqa: E402
from src.security import hash_password  # noqa: E402

# a dedicated engine/session factory for the tests, independent of the app's
TEST_ENGINE = create_engine(
    f"sqlite:///{_TMP_DB}", connect_args={"check_same_thread": False}, future=True
)
TestingSessionLocal = sessionmaker(
    autocommit=False, autoflush=False, bind=TEST_ENGINE, expire_on_commit=False
)

ADMIN_PASSWORD = "admin-password-123"
FARMER_PASSWORD = "farmer-password-123"


# --------------------------------------------------------------------------
# database lifecycle
# --------------------------------------------------------------------------


@pytest.fixture(scope="session", autouse=True)
def _create_schema():
    """build the schema once for the whole session"""

    if _TMP_DB.exists():
        _TMP_DB.unlink()

    Base.metadata.create_all(bind=TEST_ENGINE)
    yield
    Base.metadata.drop_all(bind=TEST_ENGINE)

    if _TMP_DB.exists():
        _TMP_DB.unlink()


@pytest.fixture(autouse=True)
def clean_tables():
    """
    truncate every table before each test.

    cheaper and more predictable than recreating the schema per test, and it
    keeps tests independent without each one having to clean up after itself.
    """

    with TestingSessionLocal() as db:
        for table in reversed(Base.metadata.sorted_tables):
            db.execute(table.delete())
        db.commit()

    yield


@pytest.fixture
def db():
    """a session for tests that assert against the database directly"""

    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


# --------------------------------------------------------------------------
# application + clients
# --------------------------------------------------------------------------


@pytest.fixture(scope="session")
def app():
    """the FastAPI application, with get_db pointed at the test database"""

    from src.main import app as fastapi_app

    def _override_get_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    fastapi_app.dependency_overrides[get_db] = _override_get_db

    # the app's own lifespan would create tables against the real DATABASE_URL,
    # so it is not entered here - the schema already exists for the test engine
    yield fastapi_app

    fastapi_app.dependency_overrides.clear()


@pytest.fixture
def client(app):
    """an anonymous client"""

    with TestClient(app) as test_client:
        yield test_client


def _make_user(
    username: str,
    email: str,
    password: str,
    role: UserRole,
    is_active: bool = True,
) -> User:
    user = User(
        username=username,
        email=email,
        hashed_password=hash_password(password),
        role=role,
        is_active=is_active,
    )
    with TestingSessionLocal() as session:
        session.add(user)
        session.commit()
        session.refresh(user)

    return user


@pytest.fixture
def admin_user() -> User:
    return _make_user("admin", "admin@test.local", ADMIN_PASSWORD, UserRole.ADMIN)


@pytest.fixture
def farmer_user() -> User:
    return _make_user("farmer", "farmer@test.local", FARMER_PASSWORD, UserRole.FARMER)


@pytest.fixture
def deactivated_user() -> User:
    return _make_user(
        "retired",
        "retired@test.local",
        FARMER_PASSWORD,
        UserRole.FARMER,
        is_active=False,
    )


def login(client: TestClient, username: str, password: str):
    """sign a client in through the real login form"""

    return client.post(
        "/login",
        data={"username": username, "password": password},
        follow_redirects=False,
    )


@pytest.fixture
def admin_client(client, admin_user) -> TestClient:
    """a client already signed in as an admin"""

    response = login(client, "admin", ADMIN_PASSWORD)
    assert response.status_code == 303, "admin fixture failed to sign in"

    return client


@pytest.fixture
def farmer_client(client, farmer_user) -> TestClient:
    """a client already signed in as a farmer"""

    response = login(client, "farmer", FARMER_PASSWORD)
    assert response.status_code == 303, "farmer fixture failed to sign in"

    return client


# --------------------------------------------------------------------------
# domain data factories
# --------------------------------------------------------------------------


@pytest.fixture
def today() -> date:
    return date.today()


def make_expense(
    amount: str | Decimal,
    category: ExpenseCategory = ExpenseCategory.FEED,
    on: date | None = None,
    description: str | None = None,
    animal_id: int | None = None,
) -> int:
    """insert an expense, return its id"""

    with TestingSessionLocal() as session:
        expense = Expense(
            date=on or date.today(),
            category=category,
            amount=Decimal(str(amount)),
            description=description,
            animal_id=animal_id,
        )
        session.add(expense)
        session.commit()

        return expense.id


def make_revenue(
    amount: str | Decimal,
    source: RevenueSource = RevenueSource.LIVE_ANIMAL,
    on: date | None = None,
    buyer: str | None = None,
    description: str | None = None,
    animal_id: int | None = None,
) -> int:
    """insert a revenue entry, return its id"""

    with TestingSessionLocal() as session:
        revenue = Revenue(
            date=on or date.today(),
            source=source,
            amount=Decimal(str(amount)),
            buyer=buyer,
            description=description,
            animal_id=animal_id,
        )
        session.add(revenue)
        session.commit()

        return revenue.id


def make_animal(
    tag_number: str = "PIG-001",
    breed: str = "Large White",
    sex: AnimalSex = AnimalSex.FEMALE,
    status: AnimalStatus = AnimalStatus.ACTIVE,
    pen: str | None = "Pen A",
    name: str | None = None,
    birth_date: date | None = None,
    current_weight: float | None = None,
) -> int:
    """insert an animal, return its id"""

    with TestingSessionLocal() as session:
        animal = Animal(
            tag_number=tag_number,
            breed=breed,
            sex=sex,
            status=status,
            pen=pen,
            name=name,
            birth_date=birth_date or date.today() - timedelta(days=120),
            current_weight=current_weight,
        )
        session.add(animal)
        session.commit()

        return animal.id


@pytest.fixture
def expense_factory():
    return make_expense


@pytest.fixture
def revenue_factory():
    return make_revenue


@pytest.fixture
def animal_factory():
    return make_animal


@pytest.fixture
def sample_animal(animal_factory) -> int:
    """one active animal to hang weights and ledger entries off"""

    return animal_factory(tag_number="PIG-001", name="Bacon", current_weight=90.0)


# re-exported so tests can import them from conftest directly
__all__ = [
    "ADMIN_PASSWORD",
    "FARMER_PASSWORD",
    "TestingSessionLocal",
    "UserRole",
    "ExpenseCategory",
    "RevenueSource",
    "AnimalStatus",
    "AnimalSex",
    "get_settings",
]
