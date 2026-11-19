"""
this defines the tables to be used within our application using SQLAlchemy ORM.
opted for this and not raw sql as I do not have any advanced SQL
features(views, stored procedures, triggers) that I need at the moment, hence
this works just fine.

Includes:
    * users         - authentication and RBAC
    * animals       - individual animal profiles and status
    * weight_logs   - periodic weight/growth tracking (MVP section 2.B)
    * expenses      - money out (MVP section 2.C)
    * revenues      - money in  (MVP section 2.C)
    * audit_logs    - essential CRUD, account and admin actions (History page)

all currency columns use the "Money" type so values are exact Decimals rather
than floats. see src/database/types.py for why that matters.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.database.config import Base
from src.database.types import Money
from src.schemas.animals import AnimalSex, AnimalStatus
from src.schemas.audit import (
    ACTION_ICON,
    ACTION_TONE,
    CATEGORY_LABELS,
    AuditAction,
    AuditCategory,
)
from src.schemas.financials import ExpenseCategory, RevenueSource
from src.schemas.users import UserRole
from src.utils.images import get_image_url
from src.config import get_settings

settings = get_settings()


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _enum_values(enum_cls: type[Enum]) -> list[str]:
    """
    tell SQLAlchemy's Enum column to persist the enum's *values* ("admin",
    "feed") rather than its member names ("ADMIN", "FEED").

    without this the database ends up full of SCREAMING_SNAKE_CASE and any raw
    SQL, migration or report written against the table would have to know that
    quirk.
    """

    return [member.value for member in enum_cls]


class User(Base):
    """
    defines the "users" table. stores data on users within the application.
    Contains the following rows:
        * id
        * username
        * email
        * hashed_password
        * image_path
        * role
        * created_at
        * is_active
    """

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, index=True, default=uuid.uuid4
    )
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, values_callable=_enum_values),
        default=UserRole.FARMER,
        nullable=False,
    )
    image_file: Mapped[str | None] = mapped_column(
        String(200), nullable=True, default=None
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    # NOTE: renamed from "is_deleted" (an int flag) to a real boolean, and read
    # as inverted so that the more common "is this user active" question is the
    # natural attribute to check.
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False, server_default="1"
    )

    # every farm record belongs to exactly one user. deleting the account takes
    # its records with it so nothing is left orphaned or visible to somebody else.
    animals: Mapped[list["Animal"]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan",
    )
    expenses: Mapped[list["Expense"]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan",
    )
    revenues: Mapped[list["Revenue"]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan",
    )

    @property
    def image_path(self) -> str:
        """
        decorator ensure that if a user fails to upload their image, it
        redirects to the set default profile image, otherwise It displays the
        image straight from out s3 bucket
        """
        if self.image_file:
            return get_image_url(self.image_file, "profiles")

        return "/static/images/profiles/default-profile.webp"

    @property
    def is_admin(self) -> bool:
        return self.role == UserRole.ADMIN

    def __repr__(self) -> str:
        return f"User(id={self.id!r}, name={self.username!r})"


class Animal(Base):
    """
    defines the "animals" table: tag number, profile info, status and pen.

    "current_weight" is denormalised from the latest weight log so that the
    animals list can show it without a correlated subquery per row. it is
    maintained by src/services/animal_service.py whenever a log is added.
    """

    __tablename__ = "animals"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True, autoincrement=True
    )
    # the account that owns this animal. every query on behalf of a farmer is
    # filtered by this column, so one user can never read another user's herd.
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tag_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    name: Mapped[str | None] = mapped_column(String(50), nullable=True)
    breed: Mapped[str] = mapped_column(String(50), nullable=False)
    sex: Mapped[AnimalSex] = mapped_column(
        Enum(AnimalSex, values_callable=_enum_values),
        default=AnimalSex.UNKNOWN,
        nullable=False,
    )
    birth_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    acquisition_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    source: Mapped[str | None] = mapped_column(String(100), nullable=True)
    pen: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    status: Mapped[AnimalStatus] = mapped_column(
        Enum(AnimalStatus, values_callable=_enum_values),
        default=AnimalStatus.ACTIVE,
        nullable=False,
        index=True,
    )
    current_weight: Mapped[float | None] = mapped_column(Float(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )

    owner: Mapped["User"] = relationship(back_populates="animals")
    weight_logs: Mapped[list["WeightLog"]] = relationship(
        back_populates="animal",
        cascade="all, delete-orphan",
        order_by="WeightLog.recorded_on",
    )
    expenses: Mapped[list["Expense"]] = relationship(back_populates="animal")
    revenues: Mapped[list["Revenue"]] = relationship(back_populates="animal")
    images: Mapped[list["AnimalImage"]] = relationship(
        back_populates="animal",
        cascade="all, delete-orphan",
        order_by="AnimalImage.id",
    )

    # ear tags only have to be unique within one farm. two different users may
    # both own a "PIG-001" without tripping over each other's data.
    __table_args__ = (
        UniqueConstraint("owner_id", "tag_number", name="uq_animals_owner_tag"),
    )

    @property
    def age_in_days(self) -> int | None:
        if self.birth_date is None:
            return None

        # birth_date is a date so subtraction already yields days
        return (date.today() - self.birth_date).days

    def __repr__(self) -> str:
        return f"Animal(tag={self.tag_number!r}, name={self.name!r})"


class AnimalImage(Base):
    """
    stores images linked to an animal.

    there is no "primary" image: the collection is an ordered gallery and the
    most recently uploaded image is the one displayed on the animal detail page.
    """

    __tablename__ = "animal_images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    animal_id: Mapped[int] = mapped_column(
        ForeignKey("animals.id", ondelete="CASCADE"), nullable=False, index=True
    )
    image_file: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )

    animal: Mapped[Animal] = relationship(back_populates="images")

    @property
    def image_path(self) -> str:
        """
        public url of the stored gallery image in the s3 bucket.
        """
        if self.image_file:
            return get_image_url(self.image_file, "animals")

        return "/static/images/animals/default-pig.webp"

    def __repr__(self) -> str:
        return (
            f"AnimalImage(animal_id={self.animal_id!r}, image_file={self.image_file!r})"
        )


class WeightLog(Base):
    """
    one periodic weighing of an animal, used to monitor growth. average daily
    gain is derived at read time from the preceding log rather than stored.
    """

    __tablename__ = "weight_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    animal_id: Mapped[int] = mapped_column(
        ForeignKey("animals.id", ondelete="CASCADE"), nullable=False, index=True
    )
    recorded_on: Mapped[date] = mapped_column(
        Date, nullable=False, default=date.today, index=True
    )
    weight_kg: Mapped[float] = mapped_column(Float(), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )

    animal: Mapped[Animal] = relationship(back_populates="weight_logs")

    __table_args__ = (Index("ix_weight_logs_animal_date", "animal_id", "recorded_on"),)

    def __repr__(self) -> str:
        return f"WeightLog(animal_id={self.animal_id!r}, kg={self.weight_kg!r})"


class Expense(Base):
    """
    money out. "amount" is always positive - the sign is implied by living in
    this table, which keeps the P&L arithmetic in finance_service unambiguous.
    """

    __tablename__ = "expenses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    category: Mapped[ExpenseCategory] = mapped_column(
        Enum(ExpenseCategory, values_callable=_enum_values), nullable=False, index=True
    )
    amount: Mapped[Decimal] = mapped_column(Money(), nullable=False)
    description: Mapped[str | None] = mapped_column(Text(), nullable=True)
    # optional link, per the MVP: expenses may be attributable to one animal
    animal_id: Mapped[int | None] = mapped_column(
        ForeignKey("animals.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now()
    )

    owner: Mapped["User"] = relationship(back_populates="expenses")
    animal: Mapped[Animal | None] = relationship(back_populates="expenses")

    def __repr__(self) -> str:
        return f"Expense(date={self.date!r}, category={self.category!r}, amount={self.amount!r})"


class Revenue(Base):
    """money in, from live animal sales, breeding stock or other farm outputs."""

    __tablename__ = "revenues"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    source: Mapped[RevenueSource] = mapped_column(
        Enum(RevenueSource, values_callable=_enum_values), nullable=False, index=True
    )
    amount: Mapped[Decimal] = mapped_column(Money(), nullable=False)
    buyer: Mapped[str | None] = mapped_column(String(100), nullable=True)
    description: Mapped[str | None] = mapped_column(Text(), nullable=True)
    animal_id: Mapped[int | None] = mapped_column(
        ForeignKey("animals.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now()
    )

    owner: Mapped["User"] = relationship(back_populates="revenues")
    animal: Mapped[Animal | None] = relationship(back_populates="revenues")

    def __repr__(self) -> str:
        return f"Revenue(date={self.date!r}, source={self.source!r}, amount={self.amount!r})"


class AuditLog(Base):
    """
    one essential operation in the app, written by src/services/audit.py.

    the table is deliberately not an access log: public page views, searches and
    other read-only traffic stay out of it. entries are created for changes to
    farm data, account settings and user management, plus sign-in events.

    "actor_id" is the person who performed the action. "owner_id" is the farm
    whose data was touched, which is what farmers are filtered by. deleting an
    account sets both references to NULL so the trail survives the user.
    """

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True, autoincrement=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    action: Mapped[AuditAction] = mapped_column(
        Enum(AuditAction, values_callable=_enum_values), nullable=False, index=True
    )
    category: Mapped[AuditCategory] = mapped_column(
        Enum(AuditCategory, values_callable=_enum_values), nullable=False, index=True
    )
    summary: Mapped[str] = mapped_column(String(255), nullable=False)
    details: Mapped[str | None] = mapped_column(Text(), nullable=True)
    entity_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)

    actor: Mapped[User | None] = relationship(foreign_keys=[actor_id])
    owner: Mapped[User | None] = relationship(foreign_keys=[owner_id])

    __table_args__ = (
        Index("ix_audit_logs_owner_created", "owner_id", "created_at"),
    )

    @property
    def icon(self) -> str:
        return ACTION_ICON.get(self.action, "bi-clock-history")

    @property
    def tone(self) -> str:
        return ACTION_TONE.get(self.action, "info")

    @property
    def category_label(self) -> str:
        return CATEGORY_LABELS.get(self.category, self.category.value.title())

    @property
    def actor_label(self) -> str:
        """who to show in the feed when the actor is absent or was deleted."""

        if self.actor is not None:
            return self.actor.username

        if self.action in (AuditAction.LOGIN_FAILED, AuditAction.LOGIN_BLOCKED):
            return "System"

        return "Deleted user"

    def __repr__(self) -> str:
        return f"AuditLog(action={self.action!r}, summary={self.summary!r})"
