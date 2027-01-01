"""Passkeys as the second sign-in factor and recovery codes (TRD 12 §4.3a; D-195)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.core import security
from backend.models import UserPasskey
from tests.integration.api.conftest import PASSWORD, TEST_JWT_SECRET, Principals
from tests.support.soft_authenticator import SoftAuthenticator

pytestmark = pytest.mark.integration

ORIGIN = "http://localhost:3000"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _add_passkey(
    api: TestClient, token: str, device: SoftAuthenticator, label: str = "Laptop"
) -> dict[str, Any]:
    opts = api.post("/api/v1/auth/passkeys/registration-options", headers=_auth(token))
    assert opts.status_code == 200, opts.text
    body = opts.json()
    assert body["options"]["rp"]["id"] == "localhost"
    assert body["options"]["authenticatorSelection"]["userVerification"] == "required"
    credential = device.create(body["options"])
    added = api.post(
        "/api/v1/auth/passkeys", headers=_auth(token),
        json={"credential": credential, "challenge_token": body["challenge_token"], "label": label},
    )  # fmt: skip
    assert added.status_code == 201, added.text
    result: dict[str, Any] = added.json()
    return result


def _passkey_token(api: TestClient, token: str, device: SoftAuthenticator) -> str:
    opts = api.post("/api/v1/auth/passkeys/authentication-options", headers=_auth(token)).json()
    verified = api.post(
        "/api/v1/auth/passkeys/verify", headers=_auth(token),
        json={"credential": device.get(opts["options"]),
              "challenge_token": opts["challenge_token"]},
    )  # fmt: skip
    assert verified.status_code == 200, verified.text
    body = verified.json()
    assert body["mfa_required"] is False
    access: str = body["access_token"]
    return access


def test_adding_the_first_passkey_turns_on_the_second_factor(
    api: TestClient, principals: Principals, app_session: Session
) -> None:
    token = principals.token("admin")
    device = SoftAuthenticator("localhost", ORIGIN)
    added = _add_passkey(api, token, device)
    codes = added["recovery_codes"]
    assert len(codes) == 10
    assert all(len(c) == 11 and c[5] == "-" for c in codes)
    user = principals.users["admin"]
    app_session.refresh(user)
    assert user.mfa_enabled
    stored = app_session.scalars(select(UserPasskey).where(UserPasskey.user_id == user.id)).one()
    assert stored.label == "Laptop"
    hashes = (
        app_session.execute(
            text("SELECT code_hash FROM user_recovery_codes WHERE user_id = :u"), {"u": user.id}
        )
        .scalars()
        .all()
    )
    assert len(hashes) == 10
    assert not set(codes) & set(hashes)  # only hashes are stored

    # the old password-only token now reaches only the passkey step
    blocked = api.get("/api/v1/residents", headers=_auth(token))
    assert blocked.status_code == 401
    assert blocked.json()["type"] == "urn:echowell:error:MFA_REQUIRED"
    assert api.get("/api/v1/auth/me", headers=_auth(token)).status_code == 200

    strong = _passkey_token(api, token, device)
    assert security.decode_access_token(strong, TEST_JWT_SECRET).mfa
    assert api.get("/api/v1/residents", headers=_auth(strong)).status_code == 200
    listed = api.get("/api/v1/auth/passkeys", headers=_auth(strong)).json()
    assert [p["label"] for p in listed] == ["Laptop"]
    assert listed[0]["last_used_at"] is not None


def test_the_first_passkey_returns_a_token_that_keeps_the_user_signed_in(
    api: TestClient, principals: Principals
) -> None:
    password_only = principals.token("admin")
    device = SoftAuthenticator("localhost", ORIGIN)
    session = _add_passkey(api, password_only, device)["session"]
    assert session["mfa_required"] is False
    refused = api.get("/api/v1/auth/passkeys", headers=_auth(password_only))
    assert refused.status_code == 401  # why the replacement is needed
    listed = api.get("/api/v1/auth/passkeys", headers=_auth(session["access_token"]))
    assert [p["label"] for p in listed.json()] == ["Laptop"]
    second = _add_passkey(
        api, session["access_token"], SoftAuthenticator("localhost", ORIGIN), "Phone"
    )
    assert second["recovery_codes"] is None
    assert second["session"] is None


def test_login_says_when_the_passkey_step_is_next(api: TestClient, principals: Principals) -> None:
    user = principals.add_user("clinician", email="mfa-clinician@example.test")
    login = {"email": user.email, "password": PASSWORD}
    first = api.post("/api/v1/auth/login", json=login).json()
    assert first["mfa_required"] is False
    _add_passkey(api, first["access_token"], SoftAuthenticator("localhost", ORIGIN))
    second = api.post("/api/v1/auth/login", json=login).json()
    assert second["mfa_required"] is True
    assert not security.decode_access_token(second["access_token"], TEST_JWT_SECRET).mfa


def test_a_wrong_device_pin_origin_or_challenge_is_refused(
    api: TestClient, principals: Principals
) -> None:
    token = principals.token("researcher")
    device = SoftAuthenticator("localhost", ORIGIN)
    _add_passkey(api, token, device)
    opts = api.post("/api/v1/auth/passkeys/authentication-options", headers=_auth(token)).json()
    for credential in (
        device.get(opts["options"], verified=False),  # no device PIN
        device.get(opts["options"], origin="https://evil.example"),
        device.get({"challenge": "AAAA"}),
        SoftAuthenticator("localhost", ORIGIN).get(opts["options"]),  # unknown passkey
    ):
        refused = api.post(
            "/api/v1/auth/passkeys/verify", headers=_auth(token),
            json={"credential": credential, "challenge_token": opts["challenge_token"]},
        )  # fmt: skip
        assert refused.status_code == 401, refused.text
        assert refused.json()["type"] == "urn:echowell:error:PASSKEY_INVALID"


def test_registration_without_the_device_pin_is_refused(
    api: TestClient, principals: Principals, app_session: Session
) -> None:
    token = principals.token("admin")
    opts = api.post("/api/v1/auth/passkeys/registration-options", headers=_auth(token)).json()
    credential = SoftAuthenticator("localhost", ORIGIN).create(opts["options"], verified=False)
    refused = api.post(
        "/api/v1/auth/passkeys", headers=_auth(token),
        json={"credential": credential, "challenge_token": opts["challenge_token"], "label": "X"},
    )  # fmt: skip
    assert refused.status_code == 401
    user = principals.users["admin"]
    app_session.refresh(user)
    assert not user.mfa_enabled


def test_a_recovery_code_works_once(api: TestClient, principals: Principals) -> None:
    token = principals.token("admin")
    codes = _add_passkey(api, token, SoftAuthenticator("localhost", ORIGIN))["recovery_codes"]
    used = api.post("/api/v1/auth/recovery-codes/verify", headers=_auth(token),
                    json={"code": codes[0].upper()})  # fmt: skip
    assert used.status_code == 200, used.text
    assert security.decode_access_token(used.json()["access_token"], TEST_JWT_SECRET).mfa
    again = api.post("/api/v1/auth/recovery-codes/verify", headers=_auth(token),
                     json={"code": codes[0]})  # fmt: skip
    assert again.status_code == 401
    assert again.json()["type"] == "urn:echowell:error:PASSKEY_INVALID"


def test_removing_the_last_passkey_turns_the_second_factor_off(
    api: TestClient, principals: Principals, app_session: Session
) -> None:
    token = principals.token("admin")
    device = SoftAuthenticator("localhost", ORIGIN)
    _add_passkey(api, token, device)
    strong = _passkey_token(api, token, device)
    second = SoftAuthenticator("localhost", ORIGIN)
    again = _add_passkey(api, strong, second, label="Phone")
    assert again["recovery_codes"] is None  # codes are only issued with the first passkey
    for passkey in api.get("/api/v1/auth/passkeys", headers=_auth(strong)).json():
        removed = api.delete(f"/api/v1/auth/passkeys/{passkey['id']}", headers=_auth(strong))
        assert removed.status_code == 204
    user = principals.users["admin"]
    app_session.refresh(user)
    assert not user.mfa_enabled
    count = app_session.execute(
        text("SELECT count(*) FROM user_recovery_codes WHERE user_id = :u"), {"u": user.id}
    ).scalar_one()
    assert count == 0
    assert api.get("/api/v1/residents", headers=_auth(token)).status_code == 200
