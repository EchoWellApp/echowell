"""Audit log inserts and the paged read of SEC-105 (TRD 23 §4.2.23; TRD 06 DB-011; TRD 12
SEC-100..SEC-109; FEAT-012).

Insert-only and transaction-neutral: `insert` never commits, so an audited change and its audit row
commit or roll back together (DB-011). The table is append-only (trigger and grants, PGS-018).
Only `audit_service` (writes) and `activity_service` (reads) call this module (FEAT-015-AC-07).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, Text, and_, cast, func, insert, or_, select
from sqlalchemy.orm import Session, aliased

from backend.models import ActorType, ApiKey, AuditLog, User


class AuditRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def insert(
        self,
        *,
        actor_type: ActorType,
        actor_id: str | None,
        action: str,
        entity_type: str | None,
        entity_id: str | None,
        details: dict[str, Any],
        ip: str | None = None,
        request_id: str | None = None,
    ) -> int:
        """Insert one row in the caller's transaction and return its id."""
        return int(
            self.session.execute(
                insert(AuditLog)
                .values(
                    actor_type=actor_type,
                    actor_id=actor_id,
                    action=action,
                    entity_type=entity_type,
                    entity_id=entity_id,
                    details=details,
                    ip=ip,
                    request_id=request_id,
                )
                .returning(AuditLog.id)
            ).scalar_one()
        )

    def login_failures_since(self, email: str, since: datetime) -> tuple[int, datetime | None]:
        """Count and latest time of `auth.login.failed` rows for `email` since `since` (SEC-015)."""
        count, latest = self.session.execute(
            select(func.count(), func.max(AuditLog.occurred_at)).where(
                AuditLog.action == "auth.login.failed",
                AuditLog.details["email"].astext == email,
                AuditLog.occurred_at >= since,
            )
        ).one()
        return int(count), latest

    def list_page(
        self, *, actions: list[str] | None, people_or: str | None, limit: int, offset: int
    ) -> tuple[list[tuple[AuditLog, str | None, str | None, str | None]], int]:
        """Entries newest first with the acting user's e-mail, the API key's name and the e-mail of
        the user the entry is about. `people_or` keeps users' entries plus that one action."""
        actor, subject = aliased(User), aliased(User)
        where: list[ColumnElement[bool]] = []
        if actions is not None:
            where.append(AuditLog.action.in_(actions))
        if people_or is not None:
            where.append(or_(AuditLog.actor_type == ActorType.USER, AuditLog.action == people_or))
        total = self.session.scalar(select(func.count()).select_from(AuditLog).where(*where)) or 0
        rows = self.session.execute(
            select(AuditLog, actor.email, ApiKey.name, subject.email)
            .outerjoin(
                actor,
                and_(
                    AuditLog.actor_type == ActorType.USER,
                    cast(actor.id, Text) == AuditLog.actor_id,
                ),
            )
            .outerjoin(
                ApiKey,
                and_(
                    AuditLog.actor_type == ActorType.API_KEY,
                    cast(ApiKey.id, Text) == AuditLog.actor_id,
                ),
            )
            .outerjoin(
                subject,
                and_(
                    AuditLog.entity_type == "user",
                    cast(subject.id, Text) == AuditLog.entity_id,
                ),
            )
            .where(*where)
            .order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        return [(r[0], r[1], r[2], r[3]) for r in rows], total
