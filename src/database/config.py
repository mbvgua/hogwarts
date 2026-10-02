"""
database configuration file. opted to go with SQLAlchemy ORM now instead of raw
sql since I only have a limited number of tables in the application.

we run on sqlite for local development and the test suite, but every setting
here is written so that simply swapping DATABASE_URL to the MariaDB DSN from
the readme (for example
"mysql+pymysql://user:pass@localhost:3306/hogwarts") is all that is needed to
move to production. backend specific arguments are therefore applied
conditionally rather than unconditionally.

NOTE:
    - sqlite is built into python, hence zero external dependencies for dev
    - synchronous engine for now. if we later need concurrency we can swap in
      the async engine without touching the controllers.
"""

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from src.config import get_settings

settings = get_settings()

# define database url
SQLALCHEMY_DATABASE_URL = settings.database_url

# engine arguments that only make sense on one backend
_engine_kwargs: dict = {"echo": False, "future": True}

if settings.is_sqlite:
    # sqlite is single threaded, so we opt out of the same-thread guard. this
    # lets FastAPI's threadpool serve requests from the same connection safely.
    _engine_kwargs["connect_args"] = {"check_same_thread": False}
else:
    # network databases: recycle connections so long lived deployments do not
    # trip over a server side timeout, and validate them before handing out.
    _engine_kwargs.update(
        pool_pre_ping=True,
        pool_recycle=1800,
    )

# define the engine to use
engine = create_engine(SQLALCHEMY_DATABASE_URL, **_engine_kwargs)

# create a database session factory
local_session = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    expire_on_commit=False,
)

#: conventional alias for the session factory. "local_session" is kept for
#: backwards compatibility with the original code.
SessionLocal = local_session


class Base(DeclarativeBase):
    """
    declarative base for every ORM model. lives here (rather than in
    models.py) so that "Base.metadata" is available to both the models and the
    application lifespan without a circular import.
    """


def get_db() -> Generator[Session, None, None]:
    """
    provides a session to our routes via dependency injection. the "with"
    provides context management, ensuring the session is always returned to the
    pool even if a route raises.

    tests override this dependency with "app.dependency_overrides[get_db]".
    """

    db = local_session()
    try:
        yield db
    finally:
        db.close()
