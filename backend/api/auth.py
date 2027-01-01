"""Routers for E-02 `POST /auth/login`, E-03 `POST /auth/logout`, E-04 `GET /auth/me`
(TRD 05 §4.3 API-020..API-025; TRD 19; FEAT-020)."""

# No `from __future__ import annotations`: slowapi wraps these routes, and FastAPI would resolve
# string annotations against slowapi's module globals.

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from backend.api.deps import (
    AuditWriter,
    Principal,
    authorize,
    client_ip,
    get_audit_writer,
    get_db,
    get_settings,
)
from backend.api.responses import errors
from backend.core.config import Settings
from backend.core.rate_limit import limiter, login_key, login_limit
from backend.models import ActorType, UserPasskey
from backend.models import User as UserRow
from backend.schemas.users import (
    LoginRequest,
    Passkey,
    PasskeyAdded,
    PasskeyAssertion,
    PasskeyOptions,
    PasskeyRegistration,
    RecoveryCodeRequest,
    Token,
    User,
)
from backend.services import auth_service, passkey_service
from backend.services.audit_service import AuditAction

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=Token, operation_id="login", responses=errors(401, 422, 429))
@limiter.limit(login_limit, key_func=login_key)
def login(
    request: Request,
    body: LoginRequest,
    session: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> Token:
    return auth_service.login(
        session, settings, body.email, body.password, client_ip(request), audit.committed
    )


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    operation_id="logout",
    responses=errors(401),
)
def logout(
    request: Request,
    principal: Annotated[Principal, Depends(authorize("POST /auth/logout"))],
    session: Annotated[Session, Depends(get_db)],
) -> Response:
    auth_service.logout(session, principal.require_user(), client_ip(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=User, operation_id="getMe", responses=errors(401))
def me(principal: Annotated[Principal, Depends(authorize("GET /auth/me"))]) -> User:
    return User.model_validate(principal.require_user())


# --- passkeys and recovery codes (TRD 12 §4.3a; D-195) ----------------------------------------


def _failed_writer(request: Request, audit: AuditWriter) -> passkey_service.Failed:
    def failed(user: UserRow, method: str) -> None:
        audit.committed(
            action=AuditAction.AUTH_MFA_FAILED, actor_type=ActorType.USER, actor_id=str(user.id),
            entity_type="user", entity_id=str(user.id), details={"method": method},
            ip=client_ip(request),
        )  # fmt: skip

    return failed


def _passkey_dto(row: UserPasskey) -> Passkey:
    return Passkey(
        id=row.id, label=row.label, created_at=row.created_at, last_used_at=row.last_used_at
    )


@router.get(
    "/passkeys", response_model=list[Passkey], operation_id="listPasskeys", responses=errors(401)
)
def list_passkeys(
    principal: Annotated[Principal, Depends(authorize("GET /auth/passkeys"))],
    session: Annotated[Session, Depends(get_db)],
) -> list[Passkey]:
    return [
        _passkey_dto(p) for p in passkey_service.list_passkeys(session, principal.require_user())
    ]


@router.post(
    "/passkeys/registration-options", response_model=PasskeyOptions,
    operation_id="passkeyRegistrationOptions", responses=errors(401),
)  # fmt: skip
def registration_options(
    principal: Annotated[Principal, Depends(authorize("POST /auth/passkeys/registration-options"))],
    session: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PasskeyOptions:
    user = principal.require_user()
    return PasskeyOptions(**passkey_service.registration_options(session, settings, user))


@router.post(
    "/passkeys", response_model=PasskeyAdded, status_code=status.HTTP_201_CREATED,
    operation_id="addPasskey", responses=errors(401, 422),
)  # fmt: skip
def add_passkey(
    request: Request,
    body: PasskeyRegistration,
    principal: Annotated[Principal, Depends(authorize("POST /auth/passkeys"))],
    session: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PasskeyAdded:
    passkey, codes, token = passkey_service.register(
        session, settings, principal.require_user(), dict(body.credential), body.challenge_token,
        body.label, client_ip(request),
    )  # fmt: skip
    return PasskeyAdded(passkey=_passkey_dto(passkey), recovery_codes=codes, session=token)


@router.delete(
    "/passkeys/{id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response,
    operation_id="removePasskey", responses=errors(401, 404),
)  # fmt: skip
def remove_passkey(
    request: Request,
    id: uuid.UUID,
    principal: Annotated[Principal, Depends(authorize("DELETE /auth/passkeys/{id}"))],
    session: Annotated[Session, Depends(get_db)],
) -> Response:
    passkey_service.remove(session, principal.require_user(), id, client_ip(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/passkeys/authentication-options", response_model=PasskeyOptions,
    operation_id="passkeyAuthenticationOptions", responses=errors(401, 404),
)  # fmt: skip
def authentication_options(
    principal: Annotated[
        Principal, Depends(authorize("POST /auth/passkeys/authentication-options"))
    ],
    session: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PasskeyOptions:
    user = principal.require_user()
    return PasskeyOptions(**passkey_service.authentication_options(session, settings, user))


@router.post(
    "/passkeys/verify", response_model=Token, operation_id="verifyPasskey",
    responses=errors(401, 422, 429),
)  # fmt: skip
@limiter.limit(login_limit, key_func=login_key)
def verify_passkey(
    request: Request,
    body: PasskeyAssertion,
    principal: Annotated[Principal, Depends(authorize("POST /auth/passkeys/verify"))],
    session: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> Token:
    return passkey_service.authenticate(
        session, settings, principal.require_user(), dict(body.credential),
        body.challenge_token, client_ip(request), _failed_writer(request, audit),
    )  # fmt: skip


@router.post(
    "/recovery-codes/verify", response_model=Token, operation_id="verifyRecoveryCode",
    responses=errors(401, 422, 429),
)  # fmt: skip
@limiter.limit(login_limit, key_func=login_key)
def verify_recovery_code(
    request: Request,
    body: RecoveryCodeRequest,
    principal: Annotated[Principal, Depends(authorize("POST /auth/recovery-codes/verify"))],
    session: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> Token:
    return passkey_service.use_recovery_code(
        session, settings, principal.require_user(), body.code, client_ip(request),
        _failed_writer(request, audit),
    )  # fmt: skip
