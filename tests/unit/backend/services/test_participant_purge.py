"""When the IRB withdrawal purge may run (IRB v0.2 D7; TRD 06 DB-064)."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from backend.models import Resident, ResidentStatus
from backend.services.participant_purge import (
    DATASET_LOCK_DATE,
    PurgeRefusedError,
    check_allowed,
)

pytestmark = pytest.mark.unit


def _resident(status: ResidentStatus, purged: datetime | None = None) -> Resident:
    return Resident(resident_code="H01A", status=status, data_purged_at=purged)


def test_a_withdrawn_resident_may_be_purged_until_the_lock() -> None:
    check_allowed(_resident(ResidentStatus.WITHDRAWN), DATASET_LOCK_DATE)


def test_the_purge_refuses_after_the_dataset_lock() -> None:
    with pytest.raises(PurgeRefusedError, match="locked on 2027-04-23"):
        check_allowed(_resident(ResidentStatus.WITHDRAWN), date(2027, 4, 24))


def test_the_purge_refuses_an_active_or_already_purged_resident() -> None:
    with pytest.raises(PurgeRefusedError, match="not withdrawn"):
        check_allowed(_resident(ResidentStatus.ACTIVE), date(2027, 1, 30))
    purged = _resident(ResidentStatus.WITHDRAWN, datetime(2027, 2, 1, tzinfo=UTC))
    with pytest.raises(PurgeRefusedError, match="already been purged"):
        check_allowed(purged, date(2027, 2, 2))
