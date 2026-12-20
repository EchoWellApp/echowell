"""In-app deletion for admins signed in with a passkey (D-195; TRD 12 SEC-203; IRB v0.2 D7)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.models import RawSession
from tests.integration.api.conftest import Principals
from tests.integration.api.test_sessions import SESSIONS, UsableExecutor, src05_record

pytestmark = pytest.mark.integration

DELETE_DATA = "/api/v1/residents/{code}/delete-data"
NON_USER = "/api/v1/non-user-checkins"


def _ingest(api: TestClient, principals: Principals, session_id: str, **v02: Any) -> None:
    record = src05_record(session_id)
    if v02:
        record |= {"schema_version": "0.2", **v02}
    response = api.post(SESSIONS, json=record, headers=principals.api_key("ingest"))
    assert response.status_code == 201, response.text


@pytest.fixture
def ingested(api: TestClient, roster: Session, principals: Principals) -> Session:
    app: FastAPI = api.app  # type: ignore[assignment]
    app.state.pipeline_executor = UsableExecutor()
    _ingest(api, principals, "R09-20261021-01")
    _ingest(api, principals, "R09-20261022-01", session_type="routine", speaker_check="other")
    _ingest(api, principals, "R09-20261023-01", speaker_check="uncertain")
    _ingest(api, principals, "R09-20261024-01", session_type="two_speaker", speaker_label="B",
            speaker_check="other")  # fmt: skip
    return roster


def test_only_an_admin_with_a_passkey_sign_in_may_delete(
    api: TestClient, ingested: Session, principals: Principals
) -> None:
    body = {"confirm_resident_code": "R09"}
    url = DELETE_DATA.format(code="R09")
    no_passkey = api.post(url, json=body, headers=principals.bearer("admin"))
    assert no_passkey.status_code == 401
    assert no_passkey.json()["type"] == "urn:echowell:error:MFA_REQUIRED"
    assert (
        api.post(url, json=body, headers=principals.bearer("clinician", mfa=True)).status_code
        == 403
    )
    assert api.get(NON_USER, headers=principals.bearer("admin")).status_code == 401


def test_withdraw_and_delete_keeps_the_participant_as_withdrawn(
    api: TestClient, ingested: Session, principals: Principals
) -> None:
    headers = principals.bearer("admin", mfa=True)
    url = DELETE_DATA.format(code="R09")
    wrong = api.post(url, json={"confirm_resident_code": "R08"}, headers=headers)
    assert wrong.status_code == 422
    done = api.post(url, json={"confirm_resident_code": "R09", "withdrawn_on": "2026-10-25"},
                    headers=headers)  # fmt: skip
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["withdrawn_on"] == "2026-10-25"
    assert body["row_counts"]["raw_sessions"] == 4
    status, purged = ingested.execute(
        text("SELECT status, data_purged_at IS NOT NULL FROM residents "
             "WHERE resident_code = 'R09'")
    ).one()  # fmt: skip
    assert (status, purged) == ("withdrawn", True)
    left = ingested.execute(
        text("SELECT count(*) FROM raw_sessions WHERE resident_code = 'R09'")
    ).scalar_one()
    assert left == 0
    actions = ingested.execute(
        text("SELECT action FROM audit_logs WHERE action IN "
             "('resident.withdrawn', 'resident.purged') ORDER BY id")
    ).scalars().all()  # fmt: skip
    assert actions == ["resident.withdrawn", "resident.purged"]
    again = api.post(url, json={"confirm_resident_code": "R09"}, headers=headers)
    assert again.status_code == 409
    assert again.json()["type"] == "urn:echowell:error:DELETION_NOT_ALLOWED"


def test_weekly_non_user_list_and_delete(
    api: TestClient, ingested: Session, principals: Principals
) -> None:
    headers = principals.bearer("admin", mfa=True)
    listed = api.get(NON_USER, headers=headers)
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert [i["speaker_check"] for i in items] == ["other", "uncertain"]  # not the labelled B
    assert set(items[0]) == {"raw_session_id", "resident_code", "device_code", "timestamp_utc",
                             "speaker_check", "speaker_score"}  # fmt: skip
    ids = [i["raw_session_id"] for i in items]
    routine = ingested.scalars(
        select(RawSession.id).where(RawSession.session_id == "R09-20261021-01")
    ).one()
    refused = api.post(f"{NON_USER}/delete", json={"raw_session_ids": ids, "confirm": "delete"},
                       headers=headers)  # fmt: skip
    assert refused.status_code == 422
    deleted = api.post(f"{NON_USER}/delete",
                       json={"raw_session_ids": [*ids, str(routine)], "confirm": "DELETE"},
                       headers=headers)  # fmt: skip
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {"deleted": 2}  # the routine check-in is never deleted this way
    remaining = ingested.scalars(
        select(RawSession.session_id).where(RawSession.resident_code == "R09")
        .order_by(RawSession.session_id)
    ).all()  # fmt: skip
    assert remaining == ["R09-20261021-01", "R09-20261024-01"]
    assert api.get(NON_USER, headers=headers).json()["items"] == []


def test_the_app_role_still_cannot_delete_directly(ingested: Session) -> None:
    with pytest.raises(Exception, match="permission denied|append-only"):
        ingested.execute(text("DELETE FROM raw_sessions WHERE resident_code = 'R09'"))
