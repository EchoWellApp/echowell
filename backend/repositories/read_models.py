"""Read-model derivations, computed on read and never stored (TRD 23 §4.4; FEAT-014).

TRD 06 DB-041, DB-043..DB-045, DB-065, DB-066; DME-011, DME-012; TRD 24 D-41, D-42, D-64.

Every function takes the effective as-of local date (or instant and facility time zone) and
`baseline_n` as parameters and returns plain data objects. Local dates come from `zoneinfo`, never
a fixed offset (AGT-040). Values are returned at full precision; formatting (one-decimal tallies,
"Oct 21") belongs to the API and UI (DME-014, AGT-054).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import and_, case, func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from backend.models import (
    AlarmState,
    Alert,
    AlertReview,
    AlertStatus,
    Baseline,
    CusumState,
    DataAlert,
    DataAlertKind,
    DataAlertStatus,
    DayLedgerEntry,
    DayStatus,
    Device,
    DeviceAssignment,
    Epoch,
    ProcessedSession,
    RawSession,
    Resident,
    Score,
    SessionStatus,
)

WINDOW_DAYS = 30
# Frozen baseline = the 19 feature rows plus the composite row (PGS-031).
FROZEN_BASELINE_ROWS = 20


def local_date(instant: datetime, timezone: str) -> date:
    """Facility-local calendar date of an instant (AGT-040)."""
    return instant.astimezone(ZoneInfo(timezone)).date()


@dataclass(frozen=True)
class Window:
    start: date
    end: date

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1


def window_for(enrolled_on: date, as_of_date: date) -> Window:
    """The 30 local days ending on the as-of date, never before enrolment (DB-041, D-42)."""
    return Window(max(as_of_date - timedelta(days=WINDOW_DAYS - 1), enrolled_on), as_of_date)


@dataclass(frozen=True)
class ActivityCounts:
    used: int = 0
    set_aside: int = 0
    quarantined: int = 0
    missed: int = 0
    used_days: int = 0  # local days with at least one usable check-in (same as analytics used_days)


def activity_counts(
    session: Session, residents: Iterable[Resident], as_of_date: date
) -> dict[uuid.UUID, ActivityCounts]:
    """Used, set aside, quarantined and missed in each resident's window (DB-041, FR-135).

    Duplicates are never counted (AGT-053); missed = `missing_resident` + `missing_device_gap`.
    `used_days` counts local days with at least one usable check-in, so a resident with several
    check-ins a day never reads as more used days than days in the window (issue #64, UX-063).
    """
    people = list(residents)
    if not people:
        return {}
    ids = [r.id for r in people]
    start = func.greatest(as_of_date - timedelta(days=WINDOW_DAYS - 1), Resident.enrolled_on)
    status_rows = session.execute(
        select(ProcessedSession.resident_id, ProcessedSession.status, func.count())
        .join(Resident, Resident.id == ProcessedSession.resident_id)
        .where(
            ProcessedSession.resident_id.in_(ids),
            ProcessedSession.status != SessionStatus.DUPLICATE,
            ProcessedSession.local_date.between(start, as_of_date),
        )
        .group_by(ProcessedSession.resident_id, ProcessedSession.status)
    ).all()
    missed_rows = session.execute(
        select(DayLedgerEntry.resident_id, func.count())
        .join(Resident, Resident.id == DayLedgerEntry.resident_id)
        .where(
            DayLedgerEntry.resident_id.in_(ids),
            DayLedgerEntry.status != DayStatus.CHECKED_IN,
            DayLedgerEntry.local_date.between(start, as_of_date),
        )
        .group_by(DayLedgerEntry.resident_id)
    ).all()
    used_day_rows = session.execute(
        select(
            ProcessedSession.resident_id,
            func.count(func.distinct(ProcessedSession.local_date)),
        )
        .join(Resident, Resident.id == ProcessedSession.resident_id)
        .where(
            ProcessedSession.resident_id.in_(ids),
            ProcessedSession.status == SessionStatus.USABLE,
            ProcessedSession.local_date.between(start, as_of_date),
        )
        .group_by(ProcessedSession.resident_id)
    ).all()
    counts: dict[uuid.UUID, dict[str, int]] = {rid: {} for rid in ids}
    for resident_id, count in used_day_rows:
        counts[resident_id]["used_days"] = count
    for resident_id, status, count in status_rows:
        counts[resident_id][str(status)] = count
    for resident_id, count in missed_rows:
        counts[resident_id]["missed"] = count
    return {
        rid: ActivityCounts(
            used=c.get(SessionStatus.USABLE, 0),
            set_aside=c.get(SessionStatus.SET_ASIDE, 0),
            quarantined=c.get(SessionStatus.QUARANTINED, 0),
            missed=c.get("missed", 0),
            used_days=c.get("used_days", 0),
        )
        for rid, c in counts.items()
    }


def last_checkin(session: Session, resident_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, datetime]:
    """Latest non-duplicate `processed_sessions.timestamp_utc` of any status (DB-045, D-42)."""
    rows = session.execute(
        select(ProcessedSession.resident_id, ProcessedSession.timestamp_utc)
        .where(
            ProcessedSession.resident_id.in_(list(resident_ids)),
            ProcessedSession.status != SessionStatus.DUPLICATE,
        )
        .ext(distinct_on(ProcessedSession.resident_id))
        .order_by(ProcessedSession.resident_id, ProcessedSession.timestamp_utc.desc())
    ).all()
    return {resident_id: ts for resident_id, ts in rows}


def current_epochs(session: Session, resident_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, Epoch]:
    rows = session.scalars(
        select(Epoch).where(Epoch.resident_id.in_(list(resident_ids)), Epoch.ended_at.is_(None))
    ).all()
    return {epoch.resident_id: epoch for epoch in rows}


@dataclass(frozen=True)
class BaselineProgress:
    n: int
    of: int
    frozen: bool
    first_session_date: date | None
    frozen_after_date: date | None


def _session_local_date(session: Session, epoch_id: uuid.UUID, session_id: str) -> date | None:
    return _session_local_dates(session, [(epoch_id, session_id)]).get((epoch_id, session_id))


def _session_local_dates(
    session: Session, pairs: Iterable[tuple[uuid.UUID, str]]
) -> dict[tuple[uuid.UUID, str], date]:
    """Local date of each non-duplicate `(epoch_id, session_id)` in one query."""
    wanted = sorted(set(pairs))
    if not wanted:
        return {}
    found: dict[tuple[uuid.UUID, str], date] = {}
    for epoch_id, session_id, day in session.execute(
        select(
            ProcessedSession.epoch_id, ProcessedSession.session_id, ProcessedSession.local_date
        ).where(
            tuple_(ProcessedSession.epoch_id, ProcessedSession.session_id).in_(wanted),
            ProcessedSession.status != SessionStatus.DUPLICATE,
        )
    ).all():
        if epoch_id is not None:  # duplicates (no epoch) are already excluded above
            found.setdefault((epoch_id, session_id), day)
    return found


def baseline_progress(session: Session, epoch: Epoch | None, baseline_n: int) -> BaselineProgress:
    """`min(usable in current epoch, N)` of N, frozen flag and baseline dates (DME-012)."""
    if epoch is None:
        return BaselineProgress(0, baseline_n, False, None, None)
    return baseline_progress_many(session, [epoch], baseline_n)[epoch.id]


def baseline_progress_many(
    session: Session, epochs: Iterable[Epoch], baseline_n: int
) -> dict[uuid.UUID, BaselineProgress]:
    """`baseline_progress` of several epochs with a constant number of queries, by epoch id."""
    ids = sorted({epoch.id for epoch in epochs})
    if not ids:
        return {}
    usable: dict[uuid.UUID | None, int] = dict(
        session.execute(
            select(ProcessedSession.epoch_id, func.count())
            .where(
                ProcessedSession.epoch_id.in_(ids),
                ProcessedSession.status == SessionStatus.USABLE,
                ProcessedSession.late_arrival.is_(False),
            )
            .group_by(ProcessedSession.epoch_id)
        ).all()
    )
    rows: dict[uuid.UUID, int] = dict(
        session.execute(
            select(Baseline.epoch_id, func.count())
            .where(Baseline.epoch_id.in_(ids))
            .group_by(Baseline.epoch_id)
        ).all()
    )
    composites: dict[uuid.UUID, Baseline] = {}
    for row in session.scalars(
        select(Baseline).where(Baseline.epoch_id.in_(ids), Baseline.feature_key == "composite")
    ):
        composites.setdefault(row.epoch_id, row)
    dates = _session_local_dates(
        session,
        [
            pair
            for c in composites.values()
            for pair in ((c.epoch_id, c.first_session_id), (c.epoch_id, c.frozen_after_session_id))
        ],
    )
    out = {}
    for epoch_id in ids:
        composite = composites.get(epoch_id)
        first = frozen_after = None
        if composite is not None:
            first = dates.get((epoch_id, composite.first_session_id))
            frozen_after = dates.get((epoch_id, composite.frozen_after_session_id))
        out[epoch_id] = BaselineProgress(
            n=min(int(usable.get(epoch_id) or 0), baseline_n),
            of=baseline_n,
            frozen=rows.get(epoch_id, 0) == FROZEN_BASELINE_ROWS,
            first_session_date=first,
            frozen_after_date=frozen_after,
        )
    return out


def watching_since(session: Session, epoch: Epoch | None, baseline_n: int) -> date | None:
    """First scored local date of the epoch; before any score, the day after the freeze (D-41)."""
    if epoch is None:
        return None
    first_score = session.scalar(
        select(func.min(Score.local_date)).where(Score.epoch_id == epoch.id)
    )
    if first_score is not None:
        return first_score
    progress = baseline_progress(session, epoch, baseline_n)
    if progress.frozen and progress.frozen_after_date is not None:
        return progress.frozen_after_date + timedelta(days=1)
    return None


@dataclass(frozen=True)
class AlarmFacts:
    alert_id: uuid.UUID
    alarm_since: date
    open_days: int
    tally: float | None
    reviewed: bool
    status: AlertStatus


def alarm_facts(session: Session, epoch: Epoch | None, as_of_date: date) -> AlarmFacts | None:
    """The current epoch's non-closed alert: since, open days, tally, reviewed (DME-012)."""
    if epoch is None:
        return None
    alert = session.scalars(
        select(Alert).where(Alert.epoch_id == epoch.id, Alert.status != AlertStatus.CLOSED)
    ).first()
    if alert is None:
        return None
    tally = session.scalar(
        select(CusumState.current_tally).where(CusumState.epoch_id == alert.epoch_id)
    )
    reviews = session.scalar(
        select(func.count()).select_from(AlertReview).where(AlertReview.alert_id == alert.id)
    )
    return AlarmFacts(
        alert_id=alert.id,
        alarm_since=alert.local_date,
        open_days=(as_of_date - alert.local_date).days,
        tally=tally,
        reviewed=bool(reviews),
        status=alert.status,
    )


def baseline_restarted(epoch: Epoch | None, timezone: str) -> date | None:
    """Local date of the current epoch's start when `epoch_number > 1` (DME-012)."""
    if epoch is None or epoch.epoch_number <= 1:
        return None
    return local_date(epoch.started_at, timezone)


@dataclass(frozen=True)
class RestartCause:
    cause: str
    previous_device_code: str | None
    from_value: str
    to_value: str


def restart_cause(session: Session, epoch: Epoch) -> RestartCause | None:
    """First differing part versus epoch e - 1: device, firmware, software (DB-065, D-64)."""
    if epoch.epoch_number <= 1:
        return None
    previous = session.scalars(
        select(Epoch).where(
            Epoch.resident_id == epoch.resident_id, Epoch.epoch_number == epoch.epoch_number - 1
        )
    ).first()
    if previous is None:
        return None
    codes: dict[uuid.UUID, str] = {
        device_id: code
        for device_id, code in session.execute(
            select(Device.id, Device.device_code).where(
                Device.id.in_([previous.device_id, epoch.device_id])
            )
        ).all()
    }
    previous_code = codes.get(previous.device_id)
    if previous.device_id != epoch.device_id:
        return RestartCause(
            "device", previous_code, str(previous_code), str(codes.get(epoch.device_id))
        )
    if previous.device_firmware_version != epoch.device_firmware_version:
        return RestartCause(
            "firmware",
            previous_code,
            previous.device_firmware_version,
            epoch.device_firmware_version,
        )
    if previous.extraction_software_version != epoch.extraction_software_version:
        return RestartCause(
            "software",
            previous_code,
            previous.extraction_software_version,
            epoch.extraction_software_version,
        )
    return None


@dataclass(frozen=True)
class ScorePoint:
    local_date: date
    cusum_tally: float
    alarm_state: AlarmState


@dataclass(frozen=True)
class ScoresSeries:
    points: list[ScorePoint]
    baseline_first_date: date | None
    baseline_frozen_after_date: date | None


def scores_series(session: Session, epoch: Epoch, baseline_n: int) -> ScoresSeries:
    """The epoch's scores in `local_date` order with the baseline period (DB-043)."""
    rows = session.execute(
        select(Score.local_date, Score.cusum_tally, Score.alarm_state)
        .where(Score.epoch_id == epoch.id)
        .order_by(Score.local_date)
    ).all()
    progress = baseline_progress(session, epoch, baseline_n)
    return ScoresSeries(
        points=[ScorePoint(d, tally, state) for d, tally, state in rows],
        baseline_first_date=progress.first_session_date,
        baseline_frozen_after_date=progress.frozen_after_date,
    )


def device_silent_days(session: Session, device_id: uuid.UUID, window: Window) -> list[date]:
    """Days with ≥ 1 ledger row for the device and none `checked_in` (DB-044, FR-154)."""
    rows = session.execute(
        select(DayLedgerEntry.local_date)
        .join(DeviceAssignment, DeviceAssignment.resident_id == DayLedgerEntry.resident_id)
        .where(
            DeviceAssignment.device_id == device_id,
            DeviceAssignment.valid_from <= DayLedgerEntry.local_date,
            or_(
                DeviceAssignment.valid_to.is_(None),
                DeviceAssignment.valid_to >= DayLedgerEntry.local_date,
            ),
            DayLedgerEntry.local_date.between(window.start, window.end),
        )
        .group_by(DayLedgerEntry.local_date)
        .having(
            func.count(case((DayLedgerEntry.status == DayStatus.CHECKED_IN, 1))) == 0,
        )
        .order_by(DayLedgerEntry.local_date)
    ).all()
    return [row[0] for row in rows]


def device_gap_days(session: Session, device_id: uuid.UUID, window: Window) -> list[date]:
    """Silent days of a shared device: ledger rows `missing_device_gap` (TRD 23 §4.4.2)."""
    rows = session.execute(
        select(DayLedgerEntry.local_date)
        .where(
            DayLedgerEntry.device_id == device_id,
            DayLedgerEntry.status == DayStatus.MISSING_DEVICE_GAP,
            DayLedgerEntry.local_date.between(window.start, window.end),
        )
        .group_by(DayLedgerEntry.local_date)
        .order_by(DayLedgerEntry.local_date)
    ).all()
    return [row[0] for row in rows]


@dataclass(frozen=True)
class DeviceUse:
    in_use_since: date | None
    in_use_until: date | None


def device_use(session: Session, device_id: uuid.UUID, as_of_date: date) -> DeviceUse:
    """`in_use_since` = earliest `valid_from`; `in_use_until` = NULL while an assignment covers
    the as-of date, else the latest `valid_to` (DB-066, D-82)."""
    since, latest_to = session.execute(
        select(func.min(DeviceAssignment.valid_from), func.max(DeviceAssignment.valid_to)).where(
            DeviceAssignment.device_id == device_id
        )
    ).one()
    covering = session.scalar(
        select(func.count())
        .select_from(DeviceAssignment)
        .where(
            DeviceAssignment.device_id == device_id,
            DeviceAssignment.valid_from <= as_of_date,
            or_(DeviceAssignment.valid_to.is_(None), DeviceAssignment.valid_to >= as_of_date),
        )
    )
    return DeviceUse(in_use_since=since, in_use_until=None if covering else latest_to)


def last_upload(session: Session, device_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, datetime]:
    """Max `raw_sessions.timestamp_utc` per device (TRD 23 §4.4.2)."""
    rows = session.execute(
        select(RawSession.device_id, func.max(RawSession.timestamp_utc))
        .where(RawSession.device_id.in_(list(device_ids)))
        .group_by(RawSession.device_id)
    ).all()
    return {device_id: ts for device_id, ts in rows}


@dataclass(frozen=True)
class DeviceLabel:
    device_code: str | None
    shared: bool
    was_device_code: str | None


def device_label(
    session: Session, resident: Resident, as_of_date: date, shared_device_min_residents: int
) -> DeviceLabel:
    """Current device, "(shared)" and "(was <code>)" facts of a resident (TRD 23 §4.4.1)."""
    return device_labels(session, [resident], as_of_date, shared_device_min_residents)[resident.id]


def device_labels(
    session: Session,
    residents: Iterable[Resident],
    as_of_date: date,
    shared_device_min_residents: int,
) -> dict[uuid.UUID, DeviceLabel]:
    """`device_label` of several residents with two queries, by resident id."""
    ids = sorted({r.id for r in residents})
    if not ids:
        return {}
    by_resident: dict[uuid.UUID, list[tuple[DeviceAssignment, str]]] = {rid: [] for rid in ids}
    for assignment, code in session.execute(
        select(DeviceAssignment, Device.device_code)
        .join(Device, Device.id == DeviceAssignment.device_id)
        .where(DeviceAssignment.resident_id.in_(ids))
        .order_by(DeviceAssignment.resident_id, DeviceAssignment.valid_from)
    ).all():
        by_resident[assignment.resident_id].append((assignment, code))
    current: dict[uuid.UUID, tuple[DeviceAssignment, str]] = {}
    previous: dict[uuid.UUID, tuple[DeviceAssignment, str] | None] = {}
    for rid, assignments in by_resident.items():
        for i, (assignment, code) in enumerate(assignments):
            covers = assignment.valid_from <= as_of_date and (
                assignment.valid_to is None or assignment.valid_to >= as_of_date
            )
            if covers:
                current[rid] = (assignment, code)
                previous[rid] = assignments[i - 1] if i > 0 else None
    sharers: dict[uuid.UUID, int] = {}
    device_ids = sorted({assignment.device_id for assignment, _ in current.values()})
    if device_ids:
        sharers = dict(
            session.execute(
                select(
                    DeviceAssignment.device_id,
                    func.count(func.distinct(DeviceAssignment.resident_id)),
                )
                .where(
                    DeviceAssignment.device_id.in_(device_ids),
                    DeviceAssignment.valid_from <= as_of_date,
                    or_(
                        DeviceAssignment.valid_to.is_(None),
                        DeviceAssignment.valid_to >= as_of_date,
                    ),
                )
                .group_by(DeviceAssignment.device_id)
            ).all()
        )
    labels = {}
    for rid in ids:
        if rid not in current:
            labels[rid] = DeviceLabel(None, False, None)
            continue
        assignment, code = current[rid]
        was = None
        before = previous.get(rid)
        if before is not None:
            prev_assignment, prev_code = before
            if prev_assignment.valid_to == assignment.valid_from - timedelta(days=1):
                was = prev_code
        shared = int(sharers.get(assignment.device_id) or 0) >= shared_device_min_residents
        labels[rid] = DeviceLabel(code, shared, was)
    return labels


@dataclass(frozen=True)
class CheckinEventSource:
    """One source row of a check-in log event (TRD 23 §4.4.4); DTOs are built by FEAT-028."""

    event_type: str
    local_date: date
    detail: dict[str, Any]


def checkin_event_sources(
    session: Session, resident: Resident, start: date, end: date, timezone: str
) -> list[CheckinEventSource]:
    """Alerts, first scores, baseline completion, set-aside, quarantined, missed, device-silent,
    restart rows and the first check-in of one resident between `start` and `end` (TRD 23 §4.4.4,
    FR-15; D-113, D-114)."""
    events: list[CheckinEventSource] = []
    for alert in session.scalars(
        select(Alert).where(Alert.resident_id == resident.id, Alert.local_date.between(start, end))
    ):
        detail = {
            "alert_id": alert.id, "epoch_id": alert.epoch_id, "session_id": alert.session_id,
            "cusum_value": alert.cusum_value,
        }  # fmt: skip
        events.append(CheckinEventSource("alarm_on", alert.local_date, detail))
    firsts = session.execute(
        select(Score.epoch_id, Score.local_date, ProcessedSession.session_id)
        .join(ProcessedSession, ProcessedSession.id == Score.processed_session_id)
        .where(Score.resident_id == resident.id)
        .ext(distinct_on(Score.epoch_id))
        .order_by(Score.epoch_id, Score.local_date, ProcessedSession.timestamp_utc)
    ).all()
    for epoch_id, first, session_id in firsts:
        if start <= first <= end:
            detail = {"epoch_id": epoch_id, "session_id": session_id}
            events.append(CheckinEventSource("watching_started", first, detail))
    for composite in session.scalars(
        select(Baseline).where(
            Baseline.resident_id == resident.id, Baseline.feature_key == "composite"
        )
    ):
        day = _session_local_date(session, composite.epoch_id, composite.frozen_after_session_id)
        if day is not None and start <= day <= end:
            detail = {
                "n_sessions": composite.n_sessions, "epoch_id": composite.epoch_id,
                "session_id": composite.frozen_after_session_id,
            }  # fmt: skip
            events.append(CheckinEventSource("baseline_complete", day, detail))
    for row in session.scalars(
        select(ProcessedSession).where(
            ProcessedSession.resident_id == resident.id,
            ProcessedSession.status.in_([SessionStatus.SET_ASIDE, SessionStatus.QUARANTINED]),
            ProcessedSession.local_date.between(start, end),
        )
    ):
        events.append(
            CheckinEventSource(
                str(row.status),
                row.local_date,
                {
                    "session_id": row.session_id,
                    "reasons": row.reason_text,
                    "epoch_id": row.epoch_id,
                },
            )
        )
    for entry in session.scalars(
        select(DayLedgerEntry).where(
            DayLedgerEntry.resident_id == resident.id,
            DayLedgerEntry.status != DayStatus.CHECKED_IN,
            DayLedgerEntry.local_date.between(start, end),
        )
    ):
        kind = "missed" if entry.status == DayStatus.MISSING_RESIDENT else "device_silent"
        detail = {"device_id": entry.device_id, "reason": entry.reason}
        events.append(CheckinEventSource(kind, entry.local_date, detail))
    for epoch in session.scalars(
        select(Epoch).where(and_(Epoch.resident_id == resident.id, Epoch.epoch_number > 1))
    ):
        day = local_date(epoch.started_at, timezone)
        cause = restart_cause(session, epoch)
        if start <= day <= end:
            events.append(
                CheckinEventSource(
                    "baseline_restarted",
                    day,
                    {
                        "epoch_number": epoch.epoch_number,
                        "restart_cause": cause,
                        "epoch_id": epoch.id,
                        "device_id": epoch.device_id,
                    },
                )  # fmt: skip
            )
    first_checkin = session.execute(
        select(ProcessedSession, RawSession.device_id)
        .join(RawSession, RawSession.id == ProcessedSession.raw_session_id)
        .where(
            ProcessedSession.resident_id == resident.id,
            ProcessedSession.status != SessionStatus.DUPLICATE,
        )
        .order_by(ProcessedSession.timestamp_utc, ProcessedSession.session_id)
        .limit(1)
    ).first()
    if first_checkin is not None and start <= first_checkin[0].local_date <= end:
        row, device_id = first_checkin
        detail = {"session_id": row.session_id, "epoch_id": row.epoch_id, "device_id": device_id}
        events.append(CheckinEventSource("checkins_started", row.local_date, detail))
    return events


# --- lookups for the resident and device read endpoints (FEAT-027..FEAT-029) -------------------

ATTENTION_KINDS: tuple[DataAlertKind, ...] = (
    DataAlertKind.BASELINE_STALLED,
    DataAlertKind.HIGH_SET_ASIDE,
)  # the open data-alert kinds that set needs_attention, in output order (D-114, D-115)


def open_alerts_by_epoch(
    session: Session, epoch_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, Alert]:
    """The non-closed alert of each epoch (at most one per epoch, `alerts_one_open_ux`)."""
    rows = session.scalars(
        select(Alert).where(Alert.epoch_id.in_(list(epoch_ids)), Alert.status != AlertStatus.CLOSED)
    ).all()
    return {alert.epoch_id: alert for alert in rows}


def attention_kinds(
    session: Session, resident_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, list[str]]:
    """Open `baseline_stalled` / `high_set_aside` data alerts per resident, in D-114 order."""
    found: dict[uuid.UUID, set[str]] = {}
    for resident_id, kind in session.execute(
        select(DataAlert.resident_id, DataAlert.kind).where(
            DataAlert.resident_id.in_(list(resident_ids)),
            DataAlert.status == DataAlertStatus.OPEN,
            DataAlert.kind.in_(ATTENTION_KINDS),
        )
    ).all():
        if resident_id is not None:
            found.setdefault(resident_id, set()).add(str(kind))
    return {
        rid: [str(k) for k in ATTENTION_KINDS if str(k) in kinds] for rid, kinds in found.items()
    }


def epochs_of(session: Session, resident_id: uuid.UUID) -> list[Epoch]:
    return list(
        session.scalars(
            select(Epoch).where(Epoch.resident_id == resident_id).order_by(Epoch.epoch_number)
        ).all()
    )


def composite_baseline(session: Session, epoch: Epoch | None) -> Baseline | None:
    if epoch is None:
        return None
    return session.scalars(
        select(Baseline).where(Baseline.epoch_id == epoch.id, Baseline.feature_key == "composite")
    ).first()


def feature_baselines(session: Session, epoch: Epoch | None) -> dict[str, Baseline]:
    if epoch is None:
        return {}
    rows = session.scalars(select(Baseline).where(Baseline.epoch_id == epoch.id)).all()
    return {row.feature_key: row for row in rows}


def current_tally(session: Session, epoch: Epoch | None) -> float | None:
    """`cusum_state.current_tally` of the epoch (null without an epoch or state row)."""
    if epoch is None:
        return None
    tally: float | None = session.scalar(
        select(CusumState.current_tally).where(CusumState.epoch_id == epoch.id)
    )
    return tally


def device_codes(session: Session) -> dict[uuid.UUID, str]:
    return dict(session.execute(select(Device.id, Device.device_code)).all())


@dataclass(frozen=True)
class FeatureRow:
    """One usable, non-duplicate session of an epoch with its raw, adjusted and z values."""

    processed: ProcessedSession
    raw: RawSession
    z: dict[str, float] | None


def usable_sessions(session: Session, epoch: Epoch, start: date, end: date) -> list[FeatureRow]:
    """Usable sessions of the epoch in `start..end` with raw row and score (FEAT-028-FR-13)."""
    rows = session.execute(
        select(ProcessedSession, RawSession, Score.z)
        .join(RawSession, RawSession.id == ProcessedSession.raw_session_id)
        .outerjoin(Score, Score.processed_session_id == ProcessedSession.id)
        .where(
            ProcessedSession.epoch_id == epoch.id,
            ProcessedSession.status == SessionStatus.USABLE,
            ProcessedSession.local_date.between(start, end),
        )
        .order_by(ProcessedSession.local_date, ProcessedSession.timestamp_utc)
    ).all()
    return [FeatureRow(p, r, z) for p, r, z in rows]


@dataclass(frozen=True)
class AssignmentRow:
    resident_code: str
    device_code: str
    valid_from: date
    valid_to: date | None


def assignments(session: Session) -> list[AssignmentRow]:
    """Every assignment with its codes, by resident then `valid_from` (TRD 23 §4.4.2)."""
    rows = session.execute(
        select(
            Resident.resident_code,
            Device.device_code,
            DeviceAssignment.valid_from,
            DeviceAssignment.valid_to,
        )  # fmt: skip
        .join(Resident, Resident.id == DeviceAssignment.resident_id)
        .join(Device, Device.id == DeviceAssignment.device_id)
        .order_by(Resident.resident_code, DeviceAssignment.valid_from)
    ).all()
    return [AssignmentRow(*row) for row in rows]


def devices_uploaded_on(
    session: Session, device_ids: Iterable[uuid.UUID], day: date, timezone: str
) -> set[uuid.UUID]:
    """Devices with a record whose facility-local date is `day` (D-114; duplicates repeat their
    original's timestamp, so they never add a day)."""
    tz = ZoneInfo(timezone)
    start = datetime.combine(day, datetime.min.time(), tz)
    end = datetime.combine(day + timedelta(days=1), datetime.min.time(), tz)
    rows = session.scalars(
        select(RawSession.device_id)
        .where(
            RawSession.device_id.in_(list(device_ids)),
            RawSession.timestamp_utc >= start,
            RawSession.timestamp_utc < end,
        )
        .distinct()
    ).all()
    return set(rows)


@dataclass(frozen=True)
class BaselinePeriodRow:
    """The baseline period of one frozen resident-epoch (`BaselinePeriod`, TRD 19)."""

    resident_code: str
    epoch_number: int
    first_local_date: date
    frozen_after_local_date: date
    frozen_after_session_id: str
    n_sessions: int


def baseline_periods(session: Session, epoch_ids: Iterable[uuid.UUID]) -> list[BaselinePeriodRow]:
    """Baseline periods of the frozen epochs among `epoch_ids`, by resident code and epoch."""
    rows = session.execute(
        select(Baseline, Resident.resident_code, Epoch.epoch_number)
        .join(Resident, Resident.id == Baseline.resident_id)
        .join(Epoch, Epoch.id == Baseline.epoch_id)
        .where(Baseline.epoch_id.in_(list(epoch_ids)), Baseline.feature_key == "composite")
    ).all()
    dates = _session_local_dates(
        session,
        [
            pair
            for c, _, _ in rows
            for pair in ((c.epoch_id, c.first_session_id), (c.epoch_id, c.frozen_after_session_id))
        ],
    )
    periods = []
    for composite, code, number in rows:
        first = dates.get((composite.epoch_id, composite.first_session_id))
        last = dates.get((composite.epoch_id, composite.frozen_after_session_id))
        if first is not None and last is not None:
            periods.append(
                BaselinePeriodRow(
                    code, number, first, last, composite.frozen_after_session_id,
                    composite.n_sessions,
                )
            )  # fmt: skip
    return sorted(periods, key=lambda p: (p.resident_code, p.epoch_number))


# --- the study-team summary (FEAT-035; TRD 23 §4.7.3, §4.7.4) -------------------------------

STATUS_KEYS: tuple[str, ...] = (
    "usable", "set_aside", "quarantined", "duplicate", "missing_resident", "missing_device_gap",
)  # fmt: skip


def status_counts(
    session: Session, residents: Iterable[Resident], as_of_date: date
) -> dict[uuid.UUID, dict[str, int]]:
    """Processed sessions by status and ledger days by status, enrolment to as-of (FR-240)."""
    people = list(residents)
    counts: dict[uuid.UUID, dict[str, int]] = {r.id: dict.fromkeys(STATUS_KEYS, 0) for r in people}
    ids = [r.id for r in people]
    for resident_id, status, n in session.execute(
        select(ProcessedSession.resident_id, ProcessedSession.status, func.count())
        .join(Resident, Resident.id == ProcessedSession.resident_id)
        .where(
            ProcessedSession.resident_id.in_(ids),
            ProcessedSession.local_date.between(Resident.enrolled_on, as_of_date),
        )
        .group_by(ProcessedSession.resident_id, ProcessedSession.status)
    ).all():
        counts[resident_id][str(status)] = n
    for resident_id, day_status, n in session.execute(
        select(DayLedgerEntry.resident_id, DayLedgerEntry.status, func.count())
        .join(Resident, Resident.id == DayLedgerEntry.resident_id)
        .where(
            DayLedgerEntry.resident_id.in_(ids),
            DayLedgerEntry.status != DayStatus.CHECKED_IN,
            DayLedgerEntry.local_date.between(Resident.enrolled_on, as_of_date),
        )
        .group_by(DayLedgerEntry.resident_id, DayLedgerEntry.status)
    ).all():
        counts[resident_id][str(day_status)] = n
    return counts


@dataclass(frozen=True)
class EpochOutcome:
    """One `ResidentOutcome` (TRD 23 §4.7.4): an epoch with at least one usable session."""

    resident_code: str
    epoch_number: int
    device_code: str
    usable_in_epoch: int
    baseline_formed: bool
    baseline_frozen_after: str | None
    scored_sessions: int
    first_alarm_session: str | None


def epoch_outcomes(session: Session) -> list[EpochOutcome]:
    usable = (
        select(ProcessedSession.epoch_id, func.count().label("n"))
        .where(ProcessedSession.status == SessionStatus.USABLE)
        .group_by(ProcessedSession.epoch_id)
        .subquery()
    )
    rows = session.execute(
        select(Epoch, Resident.resident_code, Device.device_code, usable.c.n)
        .join(usable, usable.c.epoch_id == Epoch.id)
        .join(Resident, Resident.id == Epoch.resident_id)
        .join(Device, Device.id == Epoch.device_id)
    ).all()
    epoch_ids = [epoch.id for epoch, *_ in rows]
    baseline_rows: dict[uuid.UUID, int] = {}
    frozen_after: dict[uuid.UUID, str] = {}
    scored: dict[uuid.UUID, int] = {}
    first_alarm: dict[uuid.UUID, str] = {}
    if epoch_ids:
        baseline_rows = dict(
            session.execute(
                select(Baseline.epoch_id, func.count(func.distinct(Baseline.feature_key)))
                .where(Baseline.epoch_id.in_(epoch_ids))
                .group_by(Baseline.epoch_id)
            ).all()
        )
        frozen_after = dict(
            session.execute(
                select(Baseline.epoch_id, Baseline.frozen_after_session_id).where(
                    Baseline.epoch_id.in_(epoch_ids), Baseline.feature_key == "composite"
                )
            ).all()
        )
        scored = dict(
            session.execute(
                select(Score.epoch_id, func.count())
                .where(Score.epoch_id.in_(epoch_ids))
                .group_by(Score.epoch_id)
            ).all()
        )
        first_alarm = dict(
            session.execute(
                select(Alert.epoch_id, Alert.session_id)
                .where(Alert.epoch_id.in_(epoch_ids))
                .ext(distinct_on(Alert.epoch_id))
                .order_by(Alert.epoch_id, Alert.triggered_at)
            ).all()
        )
    out = []
    for epoch, code, device, n in rows:
        out.append(
            EpochOutcome(
                code, epoch.epoch_number, device, int(n),
                baseline_rows.get(epoch.id, 0) == FROZEN_BASELINE_ROWS,
                frozen_after.get(epoch.id), int(scored.get(epoch.id, 0)),
                first_alarm.get(epoch.id),
            )
        )  # fmt: skip
    return out


def first_alarm_dates(session: Session) -> dict[str, date]:
    """The local date of each resident's first alert, any epoch and status (CUS-047)."""
    rows = session.execute(
        select(Resident.resident_code, func.min(Alert.local_date))
        .join(Resident, Resident.id == Alert.resident_id)
        .group_by(Resident.resident_code)
    ).all()
    return {code: day for code, day in rows}


@dataclass(frozen=True)
class ReviewOutcomeCounts:
    alarms_raised: int
    reviewed: int
    by_outcome: dict[str, int]


def review_outcome_counts(session: Session, start: date, end: date) -> ReviewOutcomeCounts:
    """Alerts of the period, those reviewed, and each one's latest outcome (CUS-049)."""
    alerts = session.scalars(select(Alert.id).where(Alert.local_date.between(start, end))).all()
    latest = session.execute(
        select(AlertReview.alert_id, AlertReview.outcome)
        .where(AlertReview.alert_id.in_(list(alerts)))
        .ext(distinct_on(AlertReview.alert_id))
        .order_by(AlertReview.alert_id, AlertReview.created_at.desc())
    ).all()
    by_outcome = {"no_concern": 0, "known_cause": 0, "referred": 0, "data_problem": 0}
    for _, outcome in latest:
        by_outcome[str(outcome)] += 1
    return ReviewOutcomeCounts(len(alerts), len(latest), by_outcome)


def usable_since(
    session: Session, resident_id: uuid.UUID, since: date | None
) -> list[ProcessedSession]:
    """The resident's usable sessions on or after `since` (all when None), any epoch (FR-201)."""
    query = select(ProcessedSession).where(
        ProcessedSession.resident_id == resident_id,
        ProcessedSession.status == SessionStatus.USABLE,
    )
    if since is not None:
        query = query.where(ProcessedSession.local_date >= since)
    return list(session.scalars(query.order_by(ProcessedSession.timestamp_utc)).all())


def open_alerts_in(session: Session, start: date, end: date) -> int:
    """Alarms first raised in the period that nobody has reviewed yet (`open`, ANL-065)."""
    return int(session.scalar(
        select(func.count()).select_from(Alert).where(
            Alert.status == AlertStatus.OPEN, Alert.local_date >= start, Alert.local_date <= end,
        )
    ) or 0)  # fmt: skip
