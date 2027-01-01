"""Passkeys as the second sign-in factor, and one-time recovery codes (TRD 12 §4.3a; D-195).

A user signs in with e-mail and password as before. If they have a passkey (`mfa_enabled`), that
token only reaches the passkey endpoints until the passkey step succeeds; the device then asks
for its own PIN, fingerprint or face (user verification is required) and a new token with
`mfa: true` is issued. The relying party is the dashboard: its ID is the host name of the first
CORS origin and every CORS origin is an accepted origin. Challenges travel in a short-lived signed
token, so nothing is stored between the two calls of a ceremony.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import jwt
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from backend.core import security
from backend.core.config import Settings
from backend.core.errors import NotFoundError, PasskeyInvalidError, TokenInvalidError
from backend.models import ActorType, User, UserPasskey, UserRecoveryCode
from backend.schemas.users import Token
from backend.schemas.users import User as UserDto
from backend.services import audit_service
from backend.services.audit_service import AuditAction

Failed = Callable[[User, str], None]  # writes `auth.mfa.failed` in its own transaction

RP_NAME = "EchoWell"
CHALLENGE_AUDIENCE = "echowell-passkey"
CHALLENGE_TTL = timedelta(minutes=5)
RECOVERY_CODE_COUNT = 10
INVALID = "The passkey could not be verified. Try again."


@dataclass(frozen=True)
class RelyingParty:
    rp_id: str
    origins: list[str]


def relying_party(settings: Settings) -> RelyingParty:
    origins = settings.cors_origin_list
    host = urlparse(origins[0]).hostname if origins else None
    if not host:
        raise PasskeyInvalidError("Passkeys are not configured.")
    return RelyingParty(host, origins)


def _secret(settings: Settings) -> str:
    if settings.jwt_secret is None:
        raise TokenInvalidError("Authentication is not configured.")
    return settings.jwt_secret.get_secret_value()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _challenge_token(settings: Settings, user: User, purpose: str, challenge: bytes) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": str(user.id), "purpose": purpose, "challenge": _b64(challenge),
        "iat": now, "exp": now + CHALLENGE_TTL, "aud": CHALLENGE_AUDIENCE,
        "iss": security.JWT_ISSUER,
    }  # fmt: skip
    return jwt.encode(claims, _secret(settings), algorithm=security.JWT_ALGORITHM)


def _challenge(settings: Settings, user: User, purpose: str, token: str) -> bytes:
    try:
        claims = jwt.decode(
            token, _secret(settings), algorithms=[security.JWT_ALGORITHM],
            audience=CHALLENGE_AUDIENCE, issuer=security.JWT_ISSUER,
            options={"require": ["sub", "exp", "purpose", "challenge"]},
        )  # fmt: skip
    except jwt.InvalidTokenError:
        raise PasskeyInvalidError("The passkey request has expired. Start again.") from None
    if claims["sub"] != str(user.id) or claims["purpose"] != purpose:
        raise PasskeyInvalidError(INVALID)
    return _unb64(str(claims["challenge"]))


def _passkeys(session: Session, user: User) -> list[UserPasskey]:
    query = select(UserPasskey).where(UserPasskey.user_id == user.id)
    return list(session.scalars(query.order_by(UserPasskey.created_at)).all())


def _token(settings: Settings, user: User, now: datetime) -> Token:
    token = security.create_access_token(
        user.id, user.role.value, _secret(settings), settings.jwt_expires_minutes, now=now,
        mfa=True,
    )  # fmt: skip
    return Token(
        access_token=token,
        token_type="bearer",  # noqa: S106 - the OAuth token type, not a secret
        expires_in=settings.jwt_expires_minutes * 60,
        user=UserDto.model_validate(user),
        mfa_required=False,
    )


def _audit(
    session: Session, user: User, action: AuditAction, details: dict[str, Any], ip: str | None
) -> None:
    audit_service.record(
        session, action=action, actor_type=ActorType.USER, actor_id=str(user.id),
        entity_type="user", entity_id=str(user.id), details=details, ip=ip,
    )  # fmt: skip


# --- registration -----------------------------------------------------------------------------


def registration_options(session: Session, settings: Settings, user: User) -> dict[str, Any]:
    rp = relying_party(settings)
    options = generate_registration_options(
        rp_id=rp.rp_id, rp_name=RP_NAME, user_id=user.id.bytes, user_name=user.email,
        user_display_name=user.display_name,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
        exclude_credentials=[
            PublicKeyCredentialDescriptor(id=p.credential_id) for p in _passkeys(session, user)
        ],
    )  # fmt: skip
    return {
        "options": _json(options_to_json(options)),
        "challenge_token": _challenge_token(settings, user, "register", options.challenge),
    }


def _json(text: str) -> dict[str, Any]:
    value: dict[str, Any] = json.loads(text)
    return value


def register(
    session: Session, settings: Settings, user: User, credential: dict[str, Any],
    challenge_token: str, label: str, ip: str | None, now: datetime | None = None,
) -> tuple[UserPasskey, list[str] | None, Token | None]:  # fmt: skip
    """Store a new passkey; the first one also turns on MFA and returns new recovery codes.

    The first one returns a new token too. The caller's password-only token is refused from then
    on, and without a replacement the user is signed out before reading the codes. Registration
    required user verification, so the user has just completed the second factor."""
    rp = relying_party(settings)
    challenge = _challenge(settings, user, "register", challenge_token)
    try:
        verified = verify_registration_response(
            credential=credential, expected_challenge=challenge, expected_rp_id=rp.rp_id,
            expected_origin=rp.origins, require_user_verification=True,
        )  # fmt: skip
    except Exception:  # every library failure is one plain refusal; details are not echoed
        raise PasskeyInvalidError(INVALID) from None
    passkey = UserPasskey(
        user_id=user.id, credential_id=verified.credential_id,
        public_key=verified.credential_public_key, sign_count=verified.sign_count, label=label,
    )  # fmt: skip
    session.add(passkey)
    codes: list[str] | None = None
    if not user.mfa_enabled:
        user.mfa_enabled = True
        codes = _new_recovery_codes(session, user)
    session.flush()
    _audit(session, user, AuditAction.AUTH_PASSKEY_ADDED, {"label": label}, ip)
    token = _token(settings, user, now or datetime.now(UTC)) if codes else None
    return passkey, codes, token


def remove(session: Session, user: User, passkey_id: uuid.UUID, ip: str | None) -> None:
    """Delete one passkey; removing the last one turns MFA off and voids the recovery codes."""
    passkey = session.get(UserPasskey, passkey_id)
    if passkey is None or passkey.user_id != user.id:
        raise NotFoundError("Passkey not found.")
    label = passkey.label
    session.delete(passkey)
    session.flush()
    if not _passkeys(session, user):
        user.mfa_enabled = False
        session.execute(delete(UserRecoveryCode).where(UserRecoveryCode.user_id == user.id))
    session.flush()
    _audit(session, user, AuditAction.AUTH_PASSKEY_REMOVED, {"label": label}, ip)


def list_passkeys(session: Session, user: User) -> list[UserPasskey]:
    return _passkeys(session, user)


# --- sign-in --------------------------------------------------------------------------------


def authentication_options(session: Session, settings: Settings, user: User) -> dict[str, Any]:
    rp = relying_party(settings)
    passkeys = _passkeys(session, user)
    if not passkeys:
        raise NotFoundError("This account has no passkey.")
    options = generate_authentication_options(
        rp_id=rp.rp_id,
        allow_credentials=[PublicKeyCredentialDescriptor(id=p.credential_id) for p in passkeys],
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    return {
        "options": _json(options_to_json(options)),
        "challenge_token": _challenge_token(settings, user, "authenticate", options.challenge),
    }


def authenticate(
    session: Session, settings: Settings, user: User, credential: dict[str, Any],
    challenge_token: str, ip: str | None, failed: Failed, now: datetime | None = None,
) -> Token:  # fmt: skip
    moment = now or datetime.now(UTC)
    rp = relying_party(settings)
    challenge = _challenge(settings, user, "authenticate", challenge_token)
    raw_id = credential.get("rawId") or credential.get("id")
    passkey = None
    if isinstance(raw_id, str):
        passkey = next(
            (p for p in _passkeys(session, user) if p.credential_id == _unb64(raw_id)), None
        )
    if passkey is None:
        failed(user, "passkey")
        raise PasskeyInvalidError(INVALID)
    try:
        verified = verify_authentication_response(
            credential=credential, expected_challenge=challenge, expected_rp_id=rp.rp_id,
            expected_origin=rp.origins, credential_public_key=passkey.public_key,
            credential_current_sign_count=passkey.sign_count, require_user_verification=True,
        )  # fmt: skip
    except Exception:  # every library failure is one plain refusal; details are not echoed
        failed(user, "passkey")
        raise PasskeyInvalidError(INVALID) from None
    passkey.sign_count = verified.new_sign_count
    passkey.last_used_at = moment
    _audit(session, user, AuditAction.AUTH_MFA_SUCCEEDED, {"method": "passkey"}, ip)
    return _token(settings, user, moment)


# --- recovery codes -------------------------------------------------------------------------


def _normalise_code(code: str) -> str:
    return code.strip().lower().replace("-", "").replace(" ", "")


def _hash_code(code: str) -> str:
    return hashlib.sha256(_normalise_code(code).encode("utf-8")).hexdigest()


def _new_recovery_codes(session: Session, user: User) -> list[str]:
    session.execute(delete(UserRecoveryCode).where(UserRecoveryCode.user_id == user.id))
    codes = []
    for _ in range(RECOVERY_CODE_COUNT):
        raw = secrets.token_hex(5)  # 40 bits each, shown as xxxxx-xxxxx
        codes.append(f"{raw[:5]}-{raw[5:]}")
        session.add(UserRecoveryCode(user_id=user.id, code_hash=_hash_code(raw)))
    return codes


def use_recovery_code(
    session: Session, settings: Settings, user: User, code: str, ip: str | None,
    failed: Failed, now: datetime | None = None,
) -> Token:  # fmt: skip
    moment = now or datetime.now(UTC)
    row = session.scalars(
        select(UserRecoveryCode).where(
            UserRecoveryCode.user_id == user.id,
            UserRecoveryCode.code_hash == _hash_code(code),
            UserRecoveryCode.used_at.is_(None),
        )
    ).first()
    if row is None:
        failed(user, "recovery_code")
        raise PasskeyInvalidError("The recovery code is not valid or was already used.")
    row.used_at = moment
    _audit(session, user, AuditAction.AUTH_MFA_SUCCEEDED, {"method": "recovery_code"}, ip)
    return _token(settings, user, moment)


__all__ = [
    "RelyingParty",
    "authenticate",
    "authentication_options",
    "list_passkeys",
    "register",
    "registration_options",
    "relying_party",
    "remove",
    "use_recovery_code",
]
