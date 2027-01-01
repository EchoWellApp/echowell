"""The activity record for admins (TRD 12 SEC-105)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.models import ActorType
from backend.services import audit_service
from backend.services.activity_service import KIND_ACTIONS
from backend.services.audit_service import AuditAction
from tests.integration.api.conftest import Principals

pytestmark = pytest.mark.integration

URL = "/api/v1/audit-logs"


@pytest.fixture
def entries(roster: Session, principals: Principals) -> Session:
    admin = principals.users["admin"]
    clinician = principals.add_user("clinician")
    actor = str(admin.id)
    audit_service.record(
        roster,
        action=AuditAction.USER_UPDATED,
        actor_type=ActorType.USER,
        actor_id=actor,
        entity_type="user",
        entity_id=str(clinician.id),
        details={"changed": ["role"]},
        ip="203.0.113.7",
    )
    audit_service.record(
        roster,
        action=AuditAction.EXPORT_CSV,
        actor_type=ActorType.USER,
        actor_id=actor,
        entity_type="route",
        entity_id="/api/v1/scores",
        details={"filters": {}, "row_count": 3},
    )
    audit_service.record(
        roster,
        action=AuditAction.RESIDENT_PURGED,
        actor_type=ActorType.USER,
        actor_id=actor,
        entity_type="resident",
        entity_id="x",
        details={"resident_code": "R08", "row_counts": {}},
    )
    audit_service.record(
        roster,
        action=AuditAction.AUTH_LOGIN_FAILED,
        actor_type=ActorType.SYSTEM,
        actor_id=None,
        entity_type="user",
        entity_id=None,
        details={"email": "nobody@example.test", "reason": "invalid_credentials"},
    )
    audit_service.record(
        roster,
        action=AuditAction.PIPELINE_RUN_FINISHED,
        actor_type=ActorType.SYSTEM,
        actor_id=None,
        entity_type="pipeline_run",
        entity_id="y",
        details={"status": "succeeded"},
    )
    roster.commit()
    return roster


@pytest.mark.req("SEC-105")
def test_an_admin_with_the_passkey_step_reads_it_newest_first(
    api: TestClient, entries: Session, principals: Principals
) -> None:
    response = api.get(URL, headers=principals.bearer("admin", mfa=True))
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [i["action"] for i in items[:4]] == [
        "auth.login.failed",
        "resident.purged",
        "export.csv",
        "user.updated",
    ]
    failed, purged, export, updated = items[:4]
    admin = principals.users["admin"].email
    assert (failed["actor_name"], failed["details"]["email"]) == (None, "nobody@example.test")
    assert (purged["actor_name"], purged["subject"]) == (admin, "R08")
    assert (export["subject"], export["details"]["row_count"]) == ("/api/v1/scores", 3)
    assert updated["subject"] != admin
    assert "@" in updated["subject"]
    assert "203.0.113.7" not in response.text


@pytest.mark.req("SEC-105")
def test_it_needs_the_passkey_step_and_the_admin_role(
    api: TestClient, entries: Session, principals: Principals
) -> None:
    no_passkey = api.get(URL, headers=principals.bearer("admin"))
    assert no_passkey.status_code == 401
    assert no_passkey.json()["type"] == "urn:echowell:error:MFA_REQUIRED"
    for role in ("clinician", "researcher"):
        assert api.get(URL, headers=principals.bearer(role, mfa=True)).status_code == 403


@pytest.mark.req("SEC-105")
def test_filters_and_pages(api: TestClient, entries: Session, principals: Principals) -> None:
    headers = principals.bearer("admin", mfa=True)

    def get(**params: str | int) -> dict[str, object]:
        response = api.get(URL, params=params, headers=headers)
        assert response.status_code == 200, response.text
        return dict(response.json())

    everything = get(kind="all")
    assert everything["items"][0]["action"] == "pipeline.run.finished"  # type: ignore[index]
    for kind, actions in KIND_ACTIONS.items():
        found = {i["action"] for i in get(kind=kind)["items"]}  # type: ignore[attr-defined]
        assert found
        assert found <= {a.value for a in actions}
    second = get(kind="all", limit=1, offset=1)
    assert second["items"] == everything["items"][1:2]  # type: ignore[index]
    assert second["total"] == everything["total"]
    assert api.get(URL, params={"kind": "nonsense"}, headers=headers).status_code == 422


@pytest.mark.req("SEC-105", "SEC-102")
def test_nothing_can_be_changed(api: TestClient, entries: Session, principals: Principals) -> None:
    headers = principals.bearer("admin", mfa=True)
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        assert api.request(method, URL, headers=headers).status_code == 405
