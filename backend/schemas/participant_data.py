"""In-app deletion (D-195; TRD 12 SEC-203; IRB v0.2 D7)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import Field

from backend.schemas.common import RequestModel, ResidentCode, ResponseModel


class ParticipantDeleteRequest(RequestModel):
    confirm_resident_code: str = Field(min_length=1, max_length=16)
    withdrawn_on: date | None = Field(
        default=None, description="used only when the participant is still active; default today"
    )


class ParticipantDataDeleted(ResponseModel):
    resident_code: ResidentCode
    withdrawn_on: date
    row_counts: dict[str, int]


class NonUserCheckin(ResponseModel):
    raw_session_id: uuid.UUID
    resident_code: ResidentCode
    device_code: str
    timestamp_utc: datetime
    speaker_check: Literal["other", "uncertain"]
    speaker_score: float | None


class NonUserCheckinList(ResponseModel):
    items: list[NonUserCheckin]


class NonUserDeleteRequest(RequestModel):
    raw_session_ids: list[uuid.UUID] = Field(min_length=1, max_length=1000)
    confirm: Literal["DELETE"]


class NonUserDeleted(ResponseModel):
    deleted: int = Field(ge=0)
