"""In-app deletion for admins (D-195; TRD 12 SEC-203; IRB v0.2 D7).

Two duties the IRB gives the coordinator:
- a participant withdraws and asks for their data to be deleted (until the dataset lock);
- check-ins the device's speaker check marked as another person, outside a labelled two-speaker
  session, are deleted at the weekly review without being listened to.

The app role cannot delete from the append-only tables, so each deletion calls one narrow
SECURITY DEFINER function (migration 0008). The API allows these endpoints only to an admin whose
token carries the passkey step.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import bindparam, func, select
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Session

from backend.core.errors import (
    DeletionNotAllowedError,
    FieldError,
    ResidentNotFoundError,
    ValidationFailedError,
)
from backend.models import ActorType, RawSession, ResidentStatus, User
from backend.repositories.resident_repository import ResidentRepository
from backend.services import audit_service, participant_purge
from backend.services.audit_service import AuditAction

CONFIRM_WORD = "DELETE"
NON_USER_CHECKS = ("other", "uncertain")


@dataclass(frozen=True)
class Deleted:
    resident_code: str
    withdrawn_on: date
    row_counts: dict[str, int]


def _audit(
    session: Session, user: User, action: AuditAction, entity_type: str, entity_id: str | None,
    details: dict[str, Any], ip: str | None,
) -> None:  # fmt: skip
    audit_service.record(
        session, action=action, actor_type=ActorType.USER, actor_id=str(user.id),
        entity_type=entity_type, entity_id=entity_id, details=details, ip=ip,
    )  # fmt: skip


def withdraw_and_delete(
    session: Session, user: User, resident_code: str, confirm: str, withdrawn_on: date | None,
    today: date, ip: str | None,
) -> Deleted:  # fmt: skip
    """Withdraw (if still active) and delete every data row of one participant."""
    if confirm != resident_code:
        raise ValidationFailedError(
            "Type the participant code again to confirm.",
            errors=[FieldError("confirm_resident_code", "invalid_format",
                               "confirm_resident_code must repeat the code.")],
        )  # fmt: skip
    residents = ResidentRepository(session)
    resident = residents.get_by_code(resident_code)
    if resident is None:
        raise ResidentNotFoundError(f"There is no participant {resident_code}.")
    if resident.status == ResidentStatus.ACTIVE:
        on = withdrawn_on or today
        if on < resident.enrolled_on:
            raise ValidationFailedError(
                "The withdrawal date is before the enrolment date.",
                errors=[FieldError("withdrawn_on", "out_of_range",
                                   "withdrawn_on is before the enrolment date.")],
            )  # fmt: skip
        residents.set_withdrawn(resident, on)
        _audit(session, user, AuditAction.RESIDENT_WITHDRAWN, "resident", str(resident.id),
               {"resident_code": resident_code, "withdrawn_on": on.isoformat()}, ip)  # fmt: skip
    try:
        participant_purge.check_allowed(resident, today)
    except participant_purge.PurgeRefusedError as exc:
        raise DeletionNotAllowedError(str(exc)) from None
    counts: dict[str, int] = session.execute(
        select(func.purge_participant_data(resident.id))
    ).scalar_one()
    session.refresh(resident)
    _audit(session, user, AuditAction.RESIDENT_PURGED, "resident", str(resident.id),
           {"resident_code": resident_code, "row_counts": counts}, ip)  # fmt: skip
    assert resident.withdrawn_on is not None  # noqa: S101 - withdrawn above or before
    return Deleted(resident_code, resident.withdrawn_on, counts)


def non_user_checkins(session: Session) -> list[RawSession]:
    """Raw check-ins flagged as another person outside a labelled two-speaker session."""
    query = (
        select(RawSession)
        .where(
            RawSession.speaker_check.in_(NON_USER_CHECKS),
            func.coalesce(RawSession.session_type, "routine") != "two_speaker",
        )
        .order_by(RawSession.timestamp_utc, RawSession.arrival_seq)
    )
    return list(session.scalars(query).all())


def delete_non_user(
    session: Session, user: User, ids: list[uuid.UUID], confirm: str, ip: str | None
) -> int:
    if confirm != CONFIRM_WORD:
        raise ValidationFailedError(
            f"Type {CONFIRM_WORD} to confirm.",
            errors=[FieldError("confirm", "invalid_format", f"confirm must be {CONFIRM_WORD}.")],
        )
    param = bindparam("ids", ids, type_=ARRAY(UUID(as_uuid=True)))
    count = int(session.execute(select(func.delete_non_user_sessions(param))).scalar_one())
    _audit(session, user, AuditAction.SESSIONS_NON_USER_DELETED, "raw_session", None,
           {"count": count}, ip)  # fmt: skip
    return count


def facility_today(now: datetime, tz: str) -> date:
    return now.astimezone(ZoneInfo(tz)).date()


__all__ = [
    "CONFIRM_WORD",
    "Deleted",
    "delete_non_user",
    "facility_today",
    "non_user_checkins",
    "withdraw_and_delete",
]
