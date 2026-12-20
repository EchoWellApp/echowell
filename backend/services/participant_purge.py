"""IRB-directed deletion of a withdrawn participant's data (TRD 06 DB-064, TRD 20 PGS-019;
IRB v0.2 D7, Spring 2027 student home testbed).

Runs only as `echowell_migrator` with `echowell.allow_purge = 'on'` (the one escape hatch of
`reject_mutation()`), from the `purge-resident` command. It deletes every data row of the
resident in FK order in the caller's transaction but keeps the `residents` row, marked withdrawn
and stamped `data_purged_at`, so the study team still sees "withdrawn from study" with no data.
The pipeline never loads a purged resident. After the dataset lock (end of week 14) feature data
are no longer deleted, so the purge refuses.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, cast

from sqlalchemy import ColumnElement, CursorResult, delete, select, text
from sqlalchemy.orm import Session

from backend.models import (
    Alert,
    AlertReview,
    Base,
    Baseline,
    CusumState,
    DataAlert,
    DayLedgerEntry,
    DeviceAssignment,
    Epoch,
    ProcessedSession,
    RawSession,
    Resident,
    ResidentStatus,
    Score,
    StaffNote,
)

# IRB v0.2 D7: feature records may be deleted until the dataset lock at the end of week 14.
DATASET_LOCK_DATE = date(2027, 4, 23)


class PurgeRefusedError(ValueError):
    """The purge must not run; the message says why, in plain language."""


def check_allowed(resident: Resident, today: date, lock_date: date = DATASET_LOCK_DATE) -> None:
    if resident.status != ResidentStatus.WITHDRAWN:
        raise PurgeRefusedError(f"resident {resident.resident_code} is not withdrawn")
    if resident.data_purged_at is not None:
        raise PurgeRefusedError(f"resident {resident.resident_code} has already been purged")
    if today > lock_date:
        raise PurgeRefusedError(
            f"the dataset was locked on {lock_date.isoformat()}; feature data are no longer "
            "deleted (IRB D7)"
        )


def purge_data(session: Session, resident: Resident, now: datetime) -> dict[str, int]:
    """Delete every data row of `resident`; return the number of rows per table."""
    session.execute(text("SET LOCAL echowell.allow_purge = 'on'"))
    rid = resident.id
    alert_ids = select(Alert.id).where(Alert.resident_id == rid).scalar_subquery()
    steps: list[tuple[str, type[Base], ColumnElement[bool]]] = [
        ("scores", Score, Score.resident_id == rid),
        ("cusum_state", CusumState, CusumState.resident_id == rid),
        ("data_alerts", DataAlert, DataAlert.resident_id == rid),
        ("alert_reviews", AlertReview, AlertReview.alert_id.in_(alert_ids)),
        ("staff_notes", StaffNote, StaffNote.resident_id == rid),
        ("alerts", Alert, Alert.resident_id == rid),
        ("baselines", Baseline, Baseline.resident_id == rid),
        ("day_ledger", DayLedgerEntry, DayLedgerEntry.resident_id == rid),
        ("processed_sessions", ProcessedSession, ProcessedSession.resident_id == rid),
        ("epochs", Epoch, Epoch.resident_id == rid),
        ("raw_sessions", RawSession, RawSession.resident_id == rid),
        ("device_assignments", DeviceAssignment, DeviceAssignment.resident_id == rid),
    ]
    counts: dict[str, int] = {}
    for name, model, condition in steps:
        result = cast("CursorResult[Any]", session.execute(delete(model).where(condition)))
        counts[name] = int(result.rowcount or 0)
    resident.data_purged_at = now
    session.flush()
    return counts


__all__ = ["DATASET_LOCK_DATE", "PurgeRefusedError", "check_allowed", "purge_data"]
