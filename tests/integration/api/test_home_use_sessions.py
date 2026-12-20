"""Schema v0.2 home-use sessions (TRD 10 §4.4a): test sessions and probable non-user check-ins
are stored but never reach the analytics engine, and a device is told so in its response."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.models import RawSession
from backend.repositories.raw_session_repository import RawSessionRepository
from backend.services import pipeline_persistence
from backend.services.session_kind import is_scorable, not_scored_reason
from tests.integration.api.conftest import Principals
from tests.integration.api.test_sessions import SESSIONS, UsableExecutor, src05_record
from tests.integration.world import T0, World

pytestmark = pytest.mark.integration


def _v02(session_id: str, **fields: Any) -> dict[str, Any]:
    return {**src05_record(session_id), "schema_version": "0.2", **fields}


def test_a_test_session_is_stored_but_not_scored(
    api: TestClient, roster: Session, principals: Principals
) -> None:
    app: FastAPI = api.app  # type: ignore[assignment]
    app.state.pipeline_executor = UsableExecutor()
    record = _v02("R09-20261021-01", session_type="acoustic_test", snr_db=4.5)
    response = api.post(SESSIONS, json=record, headers=principals.api_key("ingest"))
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status_after_processing"] == "not_scored"
    assert body["reasons"] == [
        "test session (acoustic_test): stored for engineering analysis, never scored"
    ]
    raw = roster.scalars(select(RawSession)).one()
    assert (raw.schema_version, raw.session_type, raw.snr_db) == ("0.2", "acoustic_test", 4.5)
    assert raw.speaker_label is None
    assert raw.speaker_check is None


def test_a_routine_v0_2_check_in_is_processed_as_before(
    api: TestClient, roster: Session, principals: Principals
) -> None:
    app: FastAPI = api.app  # type: ignore[assignment]
    app.state.pipeline_executor = UsableExecutor()
    record = _v02("R09-20261021-01", session_type="routine", speaker_check="match",
                  speaker_score=0.93)  # fmt: skip
    response = api.post(SESSIONS, json=record, headers=principals.api_key("ingest"))
    assert response.status_code == 201, response.text
    assert response.json()["status_after_processing"] == "usable"


def test_v0_1_devices_still_work_and_cannot_send_v0_2_fields(
    api: TestClient, roster: Session, principals: Principals
) -> None:
    app: FastAPI = api.app  # type: ignore[assignment]
    app.state.pipeline_executor = UsableExecutor()
    headers = principals.api_key("ingest")
    ok = api.post(SESSIONS, json=src05_record("R09-20261021-01"), headers=headers)
    assert ok.status_code == 201, ok.text
    assert roster.scalars(select(RawSession)).one().session_type is None
    extra = {**src05_record("R09-20261022-01"), "session_type": "routine"}
    rejected = api.post(SESSIONS, json=extra, headers=headers)
    assert rejected.status_code == 422, rejected.text
    assert [e["code"] for e in rejected.json()["errors"]] == ["extra_forbidden"]


def test_only_scorable_rows_reach_the_engine(world: World) -> None:
    repo = RawSessionRepository(world.session)
    kinds: list[dict[str, Any]] = [
        {},
        {"schema_version": "0.2", "session_type": "routine", "speaker_check": "match"},
        {"schema_version": "0.2", "session_type": "routine", "speaker_check": "not_run"},
        {"schema_version": "0.2", "session_type": "two_speaker", "speaker_label": "B"},
        {"schema_version": "0.2", "session_type": "activation_test"},
        {"schema_version": "0.2", "session_type": "commissioning"},
        {"schema_version": "0.2", "session_type": "routine", "speaker_check": "other"},
        {"schema_version": "0.2", "speaker_check": "uncertain"},
    ]
    for i, extra in enumerate(kinds):
        repo.insert(world.raw_values("R01", "D01", at=T0 + timedelta(hours=i), **extra))
    stored = world.session.scalars(select(RawSession)).all()
    assert len(stored) == len(kinds)
    assert [is_scorable(r) for r in stored] == [True, True, True] + [False] * 5
    inputs = pipeline_persistence.load_inputs(world.session, "all")
    assert len(inputs.records) == 3
    assert not_scored_reason(stored[6]) == (
        "speaker check other: possibly not the enrolled person, never scored"
    )


def test_a_purged_resident_is_never_loaded_by_the_pipeline(world: World) -> None:
    world.session.execute(
        text(
            "UPDATE residents SET status = 'withdrawn', withdrawn_on = enrolled_on, "
            "data_purged_at = now() WHERE resident_code = 'R02'"
        )
    )
    inputs = pipeline_persistence.load_inputs(world.session, "all")
    assert "R02" not in {r.resident_code for r in inputs.residents}
    assert "R02" not in inputs.scope
