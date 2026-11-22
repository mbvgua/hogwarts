"""Remove sign-in audit events

Revision ID: 67c87021af4f
Revises: 7e6290a391f9
Create Date: 2026-11-22 05:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "67c87021af4f"
down_revision: Union[str, Sequence[str], None] = "7e6290a391f9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


OLD_ACTIONS = (
    "login",
    "logout",
    "login_failed",
    "login_blocked",
    "animal_created",
    "animal_updated",
    "animal_deleted",
    "weight_logged",
    "weight_deleted",
    "animal_photo_added",
    "animal_photo_removed",
    "expense_added",
    "expense_deleted",
    "revenue_added",
    "revenue_deleted",
    "profile_updated",
    "password_changed",
    "picture_updated",
    "picture_removed",
    "account_deleted",
    "user_created",
    "user_role_changed",
    "user_activated",
    "user_deactivated",
    "user_deleted",
)

ACTIONS = OLD_ACTIONS[4:]

OLD_CATEGORIES = ("animal", "finance", "account", "admin", "auth")

CATEGORIES = OLD_CATEGORIES[:4]


def _is_mysql() -> bool:
    return op.get_bind().dialect.name in {"mysql", "mariadb"}


def upgrade() -> None:
    """Delete sign-in entries and shrink the audit enums."""
    # Sign-in rows are no longer written. Remove the existing ones before the
    # enum shrinks, otherwise MySQL/MariaDB would be left with values outside
    # the column definition.
    op.execute(
        sa.text(
            "DELETE FROM audit_logs "
            "WHERE category = 'auth' "
            "OR action IN ('login', 'logout', 'login_failed', 'login_blocked')"
        )
    )

    # SQLite stores SA enums as VARCHAR without a CHECK constraint, so no
    # column change is needed there. MariaDB uses a native ENUM.
    if _is_mysql():
        op.alter_column(
            "audit_logs",
            "action",
            existing_type=sa.Enum(*OLD_ACTIONS, name="auditaction"),
            type_=sa.Enum(*ACTIONS, name="auditaction"),
            existing_nullable=False,
        )
        op.alter_column(
            "audit_logs",
            "category",
            existing_type=sa.Enum(*OLD_CATEGORIES, name="auditcategory"),
            type_=sa.Enum(*CATEGORIES, name="auditcategory"),
            existing_nullable=False,
        )


def downgrade() -> None:
    """Restore the auth enum values.

    The deleted sign-in rows cannot be restored; this only reopens the schema
    so older code can write auth events again.
    """
    if _is_mysql():
        op.alter_column(
            "audit_logs",
            "action",
            existing_type=sa.Enum(*ACTIONS, name="auditaction"),
            type_=sa.Enum(*OLD_ACTIONS, name="auditaction"),
            existing_nullable=False,
        )
        op.alter_column(
            "audit_logs",
            "category",
            existing_type=sa.Enum(*CATEGORIES, name="auditcategory"),
            type_=sa.Enum(*OLD_CATEGORIES, name="auditcategory"),
            existing_nullable=False,
        )
