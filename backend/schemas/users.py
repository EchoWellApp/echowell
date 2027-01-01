"""User DTOs of TRD 19 §4.5 (`User`, `Role`, `LoginRequest`, `Token`, `UserCreate`, `UserUpdate`,
`UserList`)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic.config import JsonDict

from backend.schemas.common import Omitted, PageMeta, RequestModel, ResponseModel, reject_null

RoleName = Literal["admin", "clinician", "researcher"]
type Role = RoleName
_EMAIL: JsonDict = {"format": "email"}
# The password length is documented here but checked by the SEC-012 policy, so a short password
# is 422 PASSWORD_POLICY_VIOLATION rather than VALIDATION_ERROR (FEAT-037-FR-04).
_PASSWORD: JsonDict = {"minLength": 12, "maxLength": 128}


class User(ResponseModel):
    id: uuid.UUID
    email: str = Field(json_schema_extra=_EMAIL)
    display_name: str = Field(min_length=1, max_length=100)
    role: Role
    active: bool
    last_login_at: datetime | None
    created_at: datetime


class LoginRequest(RequestModel):
    email: str = Field(max_length=254, json_schema_extra=_EMAIL)
    password: str = Field(min_length=1, max_length=128)


class Token(ResponseModel):
    access_token: str
    token_type: Literal["bearer"]
    expires_in: int = Field(examples=[3600])
    user: User
    mfa_required: bool = Field(
        default=False,
        description="true: sign in with the passkey next (TRD 12 §4.3a); this token reaches only "
        "the passkey sign-in, recovery-code, me and logout endpoints",
    )


class PasskeyOptions(ResponseModel):
    """WebAuthn options for the browser and the signed challenge to send back (TRD 12 §4.3a)."""

    options: dict[str, object]
    challenge_token: str


class PasskeyRegistration(RequestModel):
    credential: dict[str, object]
    challenge_token: str = Field(min_length=1, max_length=2048)
    label: str = Field(min_length=1, max_length=60, description="which device, e.g. Laptop")


class PasskeyAssertion(RequestModel):
    credential: dict[str, object]
    challenge_token: str = Field(min_length=1, max_length=2048)


class RecoveryCodeRequest(RequestModel):
    code: str = Field(min_length=10, max_length=20)


class Passkey(ResponseModel):
    id: uuid.UUID
    label: str
    created_at: datetime
    last_used_at: datetime | None


class PasskeyAdded(ResponseModel):
    passkey: Passkey
    recovery_codes: list[str] | None = Field(
        description="shown once, only when the first passkey turns sign-in protection on"
    )
    session: Token | None = Field(
        description="sent with the recovery codes: replaces the password-only token, which stops "
        "working as soon as sign-in protection is on (TRD 12 §4.3a)"
    )


class UserCreate(RequestModel):
    email: str = Field(max_length=254, json_schema_extra=_EMAIL)
    display_name: str = Field(min_length=1, max_length=100)
    role: Role
    password: str = Field(json_schema_extra=_PASSWORD)


class UserUpdate(RequestModel):
    model_config = RequestModel.model_config | {"json_schema_extra": {"minProperties": 1}}

    display_name: Annotated[str, Field(min_length=1, max_length=100)] | Omitted = None
    role: Role | Omitted = None
    active: bool | Omitted = None
    password: Annotated[str, Field(json_schema_extra=_PASSWORD)] | Omitted = None

    _not_null = field_validator("display_name", "role", "active", "password", mode="before")(
        reject_null
    )

    @model_validator(mode="after")
    def _at_least_one(self) -> UserUpdate:
        """`minProperties: 1` (TRD 19 `UserUpdate`): an empty PATCH is 422."""
        if not any(getattr(self, name) is not None for name in self.model_fields_set):
            raise ValueError("give at least one of display_name, role, active, password")
        return self


class UserList(PageMeta):
    items: list[User]
