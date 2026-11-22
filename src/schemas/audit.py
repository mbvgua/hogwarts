"""
schemas for the in-app history trail.

the enums live here rather than on the model so that the database column, the
service that writes entries and the template that colour-codes them all share
one vocabulary. every action belongs to a category (what it touched) and a tone
(how it should read: success, info, warning or danger).
"""

from enum import Enum


class AuditCategory(str, Enum):
    """the part of the app an entry belongs to."""

    ANIMAL = "animal"
    FINANCE = "finance"
    ACCOUNT = "account"
    ADMIN = "admin"


class AuditAction(str, Enum):
    """the essential operations worth keeping a permanent record of."""

    # --- herd ---
    ANIMAL_CREATED = "animal_created"
    ANIMAL_UPDATED = "animal_updated"
    ANIMAL_DELETED = "animal_deleted"
    WEIGHT_LOGGED = "weight_logged"
    WEIGHT_DELETED = "weight_deleted"
    ANIMAL_PHOTO_ADDED = "animal_photo_added"
    ANIMAL_PHOTO_REMOVED = "animal_photo_removed"

    # --- money ---
    EXPENSE_ADDED = "expense_added"
    EXPENSE_DELETED = "expense_deleted"
    REVENUE_ADDED = "revenue_added"
    REVENUE_DELETED = "revenue_deleted"

    # --- own account ---
    PROFILE_UPDATED = "profile_updated"
    PASSWORD_CHANGED = "password_changed"
    PICTURE_UPDATED = "picture_updated"
    PICTURE_REMOVED = "picture_removed"
    ACCOUNT_DELETED = "account_deleted"

    # --- user management ---
    USER_CREATED = "user_created"
    USER_ROLE_CHANGED = "user_role_changed"
    USER_ACTIVATED = "user_activated"
    USER_DEACTIVATED = "user_deactivated"
    USER_DELETED = "user_deleted"


#: what each action touched. stored alongside the action so the feed can be
#: filtered without re-deriving the mapping in SQL.
ACTION_CATEGORY: dict[AuditAction, AuditCategory] = {
    AuditAction.ANIMAL_CREATED: AuditCategory.ANIMAL,
    AuditAction.ANIMAL_UPDATED: AuditCategory.ANIMAL,
    AuditAction.ANIMAL_DELETED: AuditCategory.ANIMAL,
    AuditAction.WEIGHT_LOGGED: AuditCategory.ANIMAL,
    AuditAction.WEIGHT_DELETED: AuditCategory.ANIMAL,
    AuditAction.ANIMAL_PHOTO_ADDED: AuditCategory.ANIMAL,
    AuditAction.ANIMAL_PHOTO_REMOVED: AuditCategory.ANIMAL,
    AuditAction.EXPENSE_ADDED: AuditCategory.FINANCE,
    AuditAction.EXPENSE_DELETED: AuditCategory.FINANCE,
    AuditAction.REVENUE_ADDED: AuditCategory.FINANCE,
    AuditAction.REVENUE_DELETED: AuditCategory.FINANCE,
    AuditAction.PROFILE_UPDATED: AuditCategory.ACCOUNT,
    AuditAction.PASSWORD_CHANGED: AuditCategory.ACCOUNT,
    AuditAction.PICTURE_UPDATED: AuditCategory.ACCOUNT,
    AuditAction.PICTURE_REMOVED: AuditCategory.ACCOUNT,
    AuditAction.ACCOUNT_DELETED: AuditCategory.ACCOUNT,
    AuditAction.USER_CREATED: AuditCategory.ADMIN,
    AuditAction.USER_ROLE_CHANGED: AuditCategory.ADMIN,
    AuditAction.USER_ACTIVATED: AuditCategory.ADMIN,
    AuditAction.USER_DEACTIVATED: AuditCategory.ADMIN,
    AuditAction.USER_DELETED: AuditCategory.ADMIN,
}

#: how an entry should read. the template turns this into the row accent and
#: category colour: green for a completed change, blue for a neutral update,
#: amber for something to notice and red for a destructive or failed action.
ACTION_TONE: dict[AuditAction, str] = {
    AuditAction.ANIMAL_CREATED: "success",
    AuditAction.ANIMAL_UPDATED: "info",
    AuditAction.ANIMAL_DELETED: "danger",
    AuditAction.WEIGHT_LOGGED: "success",
    AuditAction.WEIGHT_DELETED: "danger",
    AuditAction.ANIMAL_PHOTO_ADDED: "success",
    AuditAction.ANIMAL_PHOTO_REMOVED: "info",
    AuditAction.EXPENSE_ADDED: "success",
    AuditAction.EXPENSE_DELETED: "danger",
    AuditAction.REVENUE_ADDED: "success",
    AuditAction.REVENUE_DELETED: "danger",
    AuditAction.PROFILE_UPDATED: "info",
    AuditAction.PASSWORD_CHANGED: "success",
    AuditAction.PICTURE_UPDATED: "success",
    AuditAction.PICTURE_REMOVED: "info",
    AuditAction.ACCOUNT_DELETED: "danger",
    AuditAction.USER_CREATED: "success",
    AuditAction.USER_ROLE_CHANGED: "info",
    AuditAction.USER_ACTIVATED: "success",
    AuditAction.USER_DEACTIVATED: "warning",
    AuditAction.USER_DELETED: "danger",
}

CATEGORY_LABELS: dict[AuditCategory, str] = {
    AuditCategory.ANIMAL: "Animals",
    AuditCategory.FINANCE: "Finance",
    AuditCategory.ACCOUNT: "Account",
    AuditCategory.ADMIN: "Users",
}

#: icons for the category filter pills on the History page.
CATEGORY_ICONS: dict[AuditCategory, str] = {
    AuditCategory.ANIMAL: "bi-piggy-bank",
    AuditCategory.FINANCE: "bi-cash-coin",
    AuditCategory.ACCOUNT: "bi-person-gear",
    AuditCategory.ADMIN: "bi-people",
}
