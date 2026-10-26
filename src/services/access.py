"""
the one place that decides which farm records a signed in user may touch.

the rule is deliberately simple:

    * a farmer sees only rows whose "owner_id" is their own user id
    * an admin sees every row, because that is the role's whole purpose

everything that reads or writes animals, expenses or revenues goes through
"data_owner_id" so the two roles cannot drift apart. a return value of None
means "no owner filter", i.e. admin-wide access; any other value must be used
to filter the owning table. services never default this argument, so a new
route cannot accidentally inherit admin-style visibility by omission.
"""

from uuid import UUID

from src.database.models import User
from src.schemas.users import UserRole


def data_owner_id(user: User) -> UUID | None:
    """the owner whose rows "user" may see, or None for unrestricted access."""

    return None if user.role == UserRole.ADMIN else user.id


def is_owned_by(owner_id: UUID | None, record_owner_id: UUID) -> bool:
    """whether a row belonging to "record_owner_id" is visible in this scope."""

    return owner_id is None or record_owner_id == owner_id
