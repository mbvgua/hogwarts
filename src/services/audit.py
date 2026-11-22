"""
single writer for the in-app history trail.

controllers call "record_event" before their own commit, so the operation and
its history entry land in the same transaction. keeping the column list here
means a new route only has to describe what happened, not how it is stored.
"""

from uuid import UUID

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import models
from src.schemas.audit import ACTION_CATEGORY, AuditAction


def _client_ip(request: Request | None) -> str | None:
    """
    the address the request came from, shortened to fit the column.

    hosted deployments sit behind a proxy, so the forwarded header is preferred
    when present. it is informational only and never used for access decisions.
    """

    if request is None:
        return None

    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:45]

    return request.client.host if request.client else None


def record_event(
    db: AsyncSession,
    *,
    actor: models.User | None,
    action: AuditAction,
    summary: str,
    owner_id: UUID | None = None,
    details: str | None = None,
    entity_type: str | None = None,
    entity_id: int | str | None = None,
    request: Request | None = None,
) -> models.AuditLog:
    """
    queue one history entry on the caller's session; the caller commits.

    "owner_id" is the farm the action belongs to, defaulting to the actor. admin
    actions pass the target account or record owner instead so the affected
    farmer still sees what happened to their data.
    """

    entry = models.AuditLog(
        actor_id=actor.id if actor is not None else None,
        owner_id=owner_id if owner_id is not None else (actor.id if actor else None),
        action=action,
        category=ACTION_CATEGORY[action],
        summary=summary[:255],
        details=details,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        ip_address=_client_ip(request),
    )
    db.add(entry)

    return entry
