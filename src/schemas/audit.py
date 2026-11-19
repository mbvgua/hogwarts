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
    AUTH = "auth"


class AuditAction(str, Enum):
    """the essential operations worth keeping a permanent record of."""

    # --- sign in / out ---
    LOGIN = "login"
    LOGOUT = "logout"
    LOGIN_FAILED = "login_failed"
    LOGIN_BLOCKED = "login_blocked"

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
    AuditAction.LOGIN: AuditCategory.AUTH,
    AuditAction.LOGOUT: AuditCategory.AUTH,
    AuditAction.LOGIN_FAILED: AuditCategory.AUTH,
    AuditAction.LOGIN_BLOCKED: AuditCategory.AUTH,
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

#: how an entry should read. the template turns this into the colour of the
#: icon and rail: green for a completed change, blue for a neutral update,
#: amber for something to notice and red for a destructive or failed action.
ACTION_TONE: dict[AuditAction, str] = {
    AuditAction.LOGIN: "success",
    AuditAction.LOGOUT: "info",
    AuditAction.LOGIN_FAILED: "danger",
    AuditAction.LOGIN_BLOCKED: "danger",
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

#: bootstrap icons, chosen per action rather than per category so a weight log
#: and an animal edit are distinguishable at a glance.
ACTION_ICON: dict[AuditAction, str] = {
    AuditAction.LOGIN: "bi-box-arrow-in-right",
    AuditAction.LOGOUT: "bi-box-arrow-right",
    AuditAction.LOGIN_FAILED: "bi-shield-exclamation",
    AuditAction.LOGIN_BLOCKED: "bi-shield-lock",
    AuditAction.ANIMAL_CREATED: "bi-plus-circle",
    AuditAction.ANIMAL_UPDATED: "bi-pencil-square",
    AuditAction.ANIMAL_DELETED: "bi-trash3",
    AuditAction.WEIGHT_LOGGED: "bi-clipboard-plus",
    AuditAction.WEIGHT_DELETED: "bi-clipboard-x",
    AuditAction.ANIMAL_PHOTO_ADDED: "bi-image",
    AuditAction.ANIMAL_PHOTO_REMOVED: "bi-file-earmark-x",
    AuditAction.EXPENSE_ADDED: "bi-receipt",
    AuditAction.EXPENSE_DELETED: "bi-receipt-cutoff",
    AuditAction.REVENUE_ADDED: "bi-cash-coin",
    AuditAction.REVENUE_DELETED: "bi-trash3",
    AuditAction.PROFILE_UPDATED: "bi-person-gear",
    AuditAction.PASSWORD_CHANGED: "bi-key",
    AuditAction.PICTURE_UPDATED: "bi-camera",
    AuditAction.PICTURE_REMOVED: "bi-person-x",
    AuditAction.ACCOUNT_DELETED: "bi-person-dash",
    AuditAction.USER_CREATED: "bi-person-plus",
    AuditAction.USER_ROLE_CHANGED: "bi-person-badge",
    AuditAction.USER_ACTIVATED: "bi-person-check",
    AuditAction.USER_DEACTIVATED: "bi-person-dash",
    AuditAction.USER_DELETED: "bi-person-x",
}

CATEGORY_LABELS: dict[AuditCategory, str] = {
    AuditCategory.ANIMAL: "Animals",
    AuditCategory.FINANCE: "Finance",
    AuditCategory.ACCOUNT: "Account",
    AuditCategory.ADMIN: "Users",
    AuditCategory.AUTH: "Sign-in",
}

CATEGORY_ICONS: dict[AuditCategory, str] = {
    AuditCategory.ANIMAL: "bi-piggy-bank",
    AuditCategory.FINANCE: "bi-cash-coin",
    AuditCategory.ACCOUNT: "bi-person-gear",
    AuditCategory.ADMIN: "bi-people",
    AuditCategory.AUTH: "bi-shield-lock",
}
