"""Read side of the audit log for the Admin page (TRD 12 SEC-105). Writing stays in
`audit_service`. The IP address and request id stay in the database."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from backend.repositories.audit_repository import AuditRepository
from backend.services.audit_service import AuditAction

_SIGN_IN = (
    AuditAction.AUTH_LOGIN_SUCCEEDED,
    AuditAction.AUTH_LOGIN_FAILED,
    AuditAction.AUTH_LOGOUT,
    AuditAction.AUTH_MFA_SUCCEEDED,
    AuditAction.AUTH_MFA_FAILED,
    AuditAction.AUTH_PASSKEY_ADDED,
    AuditAction.AUTH_PASSKEY_REMOVED,
)
KIND_ACTIONS: dict[str, tuple[AuditAction, ...]] = {
    "sign_in": _SIGN_IN,
    "export": (AuditAction.EXPORT_CSV,),
    "deletion": (
        AuditAction.RESIDENT_WITHDRAWN,
        AuditAction.RESIDENT_PURGED,
        AuditAction.SESSIONS_NON_USER_DELETED,
    ),
    "refused": (AuditAction.ACCESS_DENIED, AuditAction.AUTH_LOGIN_FAILED,
                AuditAction.AUTH_MFA_FAILED),
}  # fmt: skip


def list_activity(
    session: Session, *, kind: str, limit: int, offset: int
) -> tuple[list[dict[str, Any]], int]:
    """Newest first. `people` is every entry by a signed-in user plus failed sign-ins."""
    actions = KIND_ACTIONS.get(kind)
    rows, total = AuditRepository(session).list_page(
        actions=[a.value for a in actions] if actions else None,
        people_or=AuditAction.AUTH_LOGIN_FAILED.value if kind == "people" else None,
        limit=limit,
        offset=offset,
    )
    items = []
    for row, user_email, key_name, subject_email in rows:
        details = row.details
        subject = details.get("resident_code") or subject_email
        if subject is None and row.entity_type == "route":
            subject = row.entity_id
        items.append(
            {
                "id": row.id,
                "occurred_at": row.occurred_at,
                "actor_type": row.actor_type.value,
                "actor_name": user_email or key_name,
                "action": row.action,
                "subject": subject,
                "details": details,
            }
        )
    return items, total
