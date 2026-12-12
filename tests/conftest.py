"""
shared pytest fixtures.

the application is async (async SQLAlchemy + aiosqlite) while the tests are
deliberately plain ``def`` functions, so this module wires the two together:

* one throwaway sqlite file per test session. the app talks to it through an
  async engine, and the tests read it through a separate sync engine. both point
  at the same file, and WAL mode lets a reader and a writer coexist.
* the app's ``get_db`` dependency is overridden to hand out async sessions from
  the test database, and ``resolve_session_user`` (which opens its own session
  outside the dependency graph) is pointed at it too.
* ``AsyncSessionLocal`` / ``async_call`` let a synchronous test exercise the
  async service layer with ``asyncio.run``. the async engine uses ``NullPool``
  so no connection is ever reused across two event loops.

the environment is populated before any ``src`` import because settings are
cached and the engine is built at import time.
"""

import asyncio
import os
import tempfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

# --- environment, before any src.* import ------------------------------------
_TMP_DB = Path(tempfile.gettempdir()) / f"sowcrates_test_{os.getpid()}.db"

os.environ.update(
    {
        "ENVIRONMENT": "testing",
        "PRODUCTION_DATABASE_URL": f"sqlite+aiosqlite:///{_TMP_DB}",
        "SESSION_HTTPS_ONLY": "false",
        "SECRET_KEY": "test-secret-key-not-for-production",
        "AWS_BUCKET_NAME": "test-bucket",
        "AWS_REGION": "us-east-1",
        "DEMO_USERNAME": "demo",
        "DEMO_EMAIL": "demo@test.local",
        "DEMO_PASSWORD": "demo-password-123",
        "USERNAME": "testuser",
        "EMAIL": "owner@test.local",
        "PHONE_NUMBER": "0700 000 000",
        # an empty host makes the contact endpoint report "unavailable" instead
        # of trying to reach a real mail server.
        "SMTP_HOST": "",
        "SMTP_PORT": "587",
        "SMTP_USERNAME": "",
        "SMTP_PASSWORD": "test-smtp-password",
        "SMTP_FROM_EMAIL": "",
        "SMTP_USE_TLS": "true",
    }
)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, event  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from src.config import get_settings  # noqa: E402
from src.database import models as models  # noqa: E402,F401
from src.database.config import Base, get_db  # noqa: E402
from src.database.models import (  # noqa: E402
    Animal,
    Expense,
    Revenue,
    User,
    WeightLog,
)
from src.schemas.animals import AnimalSex, AnimalStatus  # noqa: E402
from src.schemas.financials import ExpenseCategory, RevenueSource  # noqa: E402
from src.schemas.users import UserRole  # noqa: E402
from src.security import hash_password  # noqa: E402

# a fresh settings object so nothing cached from a previous run leaks in
get_settings.cache_clear()
get_settings()

# --------------------------------------------------------------------------
# engines: sync for assertions/factories, async for the application
# --------------------------------------------------------------------------

TEST_ENGINE = create_engine(
    f"sqlite:///{_TMP_DB}",
    connect_args={"check_same_thread": False, "timeout": 30},
    future=True,
)
TestingSessionLocal = sessionmaker(
    autocommit=False, autoflush=False, bind=TEST_ENGINE, expire_on_commit=False
)


@event.listens_for(TEST_ENGINE, "connect")
def _sync_pragmas(dbapi_connection, _record):  # noqa: ANN001
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=10000")
    cursor.close()


ASYNC_ENGINE = create_async_engine(
    f"sqlite+aiosqlite:///{_TMP_DB}",
    future=True,
    poolclass=NullPool,
)


@event.listens_for(ASYNC_ENGINE.sync_engine, "connect")
def _async_pragmas(dbapi_connection, _record):  # noqa: ANN001
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=10000")
    cursor.close()


AsyncSessionLocal = async_sessionmaker(
    ASYNC_ENGINE,
    class_=AsyncSession,
    expire_on_commit=False,
)

ADMIN_PASSWORD = "admin-password-123"
FARMER_PASSWORD = "farmer-password-123"


# --------------------------------------------------------------------------
# database lifecycle
# --------------------------------------------------------------------------


@pytest.fixture(scope="session", autouse=True)
def _create_schema():
    """build the schema once for the whole session, then drop the file."""

    if _TMP_DB.exists():
        _TMP_DB.unlink()

    Base.metadata.create_all(bind=TEST_ENGINE)
    yield

    Base.metadata.drop_all(bind=TEST_ENGINE)
    TEST_ENGINE.dispose()

    if _TMP_DB.exists():
        _TMP_DB.unlink()


@pytest.fixture(autouse=True)
def clean_tables():
    """
    empty every table before each test.

    children are deleted before their parents so the foreign keys stay happy;
    ``sorted_tables`` is parent-first, hence the reversal.
    """

    with TestingSessionLocal() as db:
        for table in reversed(Base.metadata.sorted_tables):
            db.execute(table.delete())
        db.commit()

    yield


@pytest.fixture
def db():
    """a sync session for assertions and setup that is not HTTP driven."""

    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


# --------------------------------------------------------------------------
# async helpers
# --------------------------------------------------------------------------


def async_call(fn, *args, **kwargs):
    """
    run an async service function against a fresh session.

    the service layer takes the session as its first argument, so
    ``async_call(finance.summarize, owner_id)`` becomes
    ``await finance.summarize(session, owner_id)``. a fresh session per call
    keeps the caller from having to manage an event loop.
    """

    async def _run():
        async with AsyncSessionLocal() as session:
            return await fn(session, *args, **kwargs)

    return asyncio.run(_run())


def run_async(coro):
    """run an arbitrary coroutine to completion (for multi-step scenarios)."""

    return asyncio.run(coro)


# --------------------------------------------------------------------------
# application + clients
# --------------------------------------------------------------------------


@pytest.fixture(scope="session")
def app():
    """the FastAPI application, with every database access pointed at the test db."""

    import src.utils.auth as auth_utils
    from src.main import app as fastapi_app

    async def _override_get_db():
        async with AsyncSessionLocal() as session:
            yield session

    fastapi_app.dependency_overrides[get_db] = _override_get_db

    # resolve_session_user is used by the error handlers, outside the normal
    # dependency graph, so it has its own module-level session factory.
    original_session_factory = auth_utils.AsyncSessionLocal
    auth_utils.AsyncSessionLocal = AsyncSessionLocal

    yield fastapi_app

    auth_utils.AsyncSessionLocal = original_session_factory
    fastapi_app.dependency_overrides.clear()


@pytest.fixture
def client(app):
    """an anonymous client."""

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
    return _make_user("admin", "admin@example.com", ADMIN_PASSWORD, UserRole.ADMIN)


@pytest.fixture
def farmer_user() -> User:
    return _make_user("farmer", "farmer@example.com", FARMER_PASSWORD, UserRole.FARMER)


@pytest.fixture
def other_user() -> User:
    """a second farmer, used to prove one farm cannot read another's records."""

    return _make_user("other", "other@example.com", FARMER_PASSWORD, UserRole.FARMER)


@pytest.fixture
def deactivated_user() -> User:
    return _make_user(
        "retired",
        "retired@example.com",
        FARMER_PASSWORD,
        UserRole.FARMER,
        is_active=False,
    )


def login(client: TestClient, username: str, password: str):
    """sign a client in through the real login form."""

    return client.post(
        "/api/auth/login",
        data={"username": username, "password": password},
        follow_redirects=False,
    )


def logout(client: TestClient):
    return client.post("/api/auth/logout", follow_redirects=False)


@pytest.fixture
def admin_client(client, admin_user) -> TestClient:
    """a client already signed in as an admin."""

    response = login(client, "admin", ADMIN_PASSWORD)
    assert response.status_code == 303, "admin fixture failed to sign in"

    return client


@pytest.fixture
def farmer_client(client, farmer_user) -> TestClient:
    """a client already signed in as a farmer."""

    response = login(client, "farmer", FARMER_PASSWORD)
    assert response.status_code == 303, "farmer fixture failed to sign in"

    return client


@pytest.fixture
def other_client(app, other_user) -> TestClient:
    """a second, independent client signed in as another farmer."""

    with TestClient(app) as test_client:
        response = login(test_client, "other", FARMER_PASSWORD)
        assert response.status_code == 303, "other fixture failed to sign in"
        yield test_client


# --------------------------------------------------------------------------
# domain data factories
# --------------------------------------------------------------------------


@pytest.fixture
def today() -> date:
    return date.today()


def make_expense(
    owner_id,
    amount: str | Decimal,
    category: ExpenseCategory = ExpenseCategory.FEED,
    on: date | None = None,
    description: str | None = None,
    animal_id: int | None = None,
) -> int:
    """insert an expense, return its id."""

    with TestingSessionLocal() as session:
        expense = Expense(
            owner_id=owner_id,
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
    owner_id,
    amount: str | Decimal,
    source: RevenueSource = RevenueSource.LIVE_ANIMAL,
    on: date | None = None,
    buyer: str | None = None,
    description: str | None = None,
    animal_id: int | None = None,
) -> int:
    """insert a revenue entry, return its id."""

    with TestingSessionLocal() as session:
        revenue = Revenue(
            owner_id=owner_id,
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
    owner_id,
    tag_number: str = "PIG-001",
    breed: str = "Large White",
    sex: AnimalSex = AnimalSex.FEMALE,
    status: AnimalStatus = AnimalStatus.ACTIVE,
    pen: str | None = "Pen A",
    name: str | None = None,
    birth_date: date | None = None,
    current_weight: float | None = None,
) -> int:
    """insert an animal, return its id."""

    with TestingSessionLocal() as session:
        animal = Animal(
            owner_id=owner_id,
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
def expense_factory(farmer_user):
    def _factory(amount, **kwargs):
        owner_id = kwargs.pop("owner_id", farmer_user.id)
        return make_expense(owner_id, amount, **kwargs)

    return _factory


@pytest.fixture
def revenue_factory(farmer_user):
    def _factory(amount, **kwargs):
        owner_id = kwargs.pop("owner_id", farmer_user.id)
        return make_revenue(owner_id, amount, **kwargs)

    return _factory


@pytest.fixture
def animal_factory(farmer_user):
    def _factory(**kwargs):
        owner_id = kwargs.pop("owner_id", farmer_user.id)
        return make_animal(owner_id, **kwargs)

    return _factory


@pytest.fixture
def sample_animal(animal_factory) -> int:
    """one active animal to hang weights and ledger entries off."""

    return animal_factory(tag_number="PIG-001", name="Bacon", current_weight=90.0)


# re-exported so tests can import them from conftest directly
__all__ = [
    "ADMIN_PASSWORD",
    "FARMER_PASSWORD",
    "TestingSessionLocal",
    "AsyncSessionLocal",
    "async_call",
    "run_async",
    "login",
    "logout",
    "UserRole",
    "ExpenseCategory",
    "RevenueSource",
    "AnimalStatus",
    "AnimalSex",
    "get_settings",
]
