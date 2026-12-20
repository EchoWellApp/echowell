"""In-app deletion for admins signed in with a passkey (D-195; TRD 12 SEC-203; IRB v0.2 D7):
`POST /residents/{resident_code}/delete-data`, `GET /non-user-checkins`,
`POST /non-user-checkins/delete`."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from backend.api.deps import Principal, authorize, client_ip, get_db, get_settings
from backend.api.responses import errors
from backend.core.config import Settings
from backend.schemas.participant_data import (
    NonUserCheckin,
    NonUserCheckinList,
    NonUserDeleted,
    NonUserDeleteRequest,
    ParticipantDataDeleted,
    ParticipantDeleteRequest,
)
from backend.services import participant_data_service as service

router = APIRouter(tags=["residents"])


@router.post(
    "/residents/{resident_code}/delete-data", response_model=ParticipantDataDeleted,
    operation_id="deleteParticipantData", responses=errors(401, 403, 404, 409, 422),
)  # fmt: skip
def delete_participant_data(
    request: Request,
    resident_code: str,
    body: ParticipantDeleteRequest,
    principal: Annotated[
        Principal, Depends(authorize("POST /residents/{resident_code}/delete-data"))
    ],
    session: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ParticipantDataDeleted:
    today = service.facility_today(datetime.now(UTC), settings.facility_tz)
    done = service.withdraw_and_delete(
        session, principal.require_user(), resident_code, body.confirm_resident_code,
        body.withdrawn_on, today, client_ip(request),
    )  # fmt: skip
    return ParticipantDataDeleted(
        resident_code=done.resident_code, withdrawn_on=done.withdrawn_on,
        row_counts=done.row_counts,
    )  # fmt: skip


@router.get(
    "/non-user-checkins", response_model=NonUserCheckinList,
    operation_id="listNonUserCheckins", responses=errors(401, 403),
)  # fmt: skip
def list_non_user_checkins(
    _: Annotated[Principal, Depends(authorize("GET /non-user-checkins"))],
    session: Annotated[Session, Depends(get_db)],
) -> NonUserCheckinList:
    return NonUserCheckinList(
        items=[
            NonUserCheckin(
                raw_session_id=r.id,
                resident_code=r.resident_code,
                device_code=r.device_code,
                timestamp_utc=r.timestamp_utc,
                speaker_check=r.speaker_check,
                speaker_score=r.speaker_score,
            )  # fmt: skip
            for r in service.non_user_checkins(session)
        ]
    )


@router.post(
    "/non-user-checkins/delete", response_model=NonUserDeleted,
    operation_id="deleteNonUserCheckins", responses=errors(401, 403, 422),
)  # fmt: skip
def delete_non_user_checkins(
    request: Request,
    body: NonUserDeleteRequest,
    principal: Annotated[Principal, Depends(authorize("POST /non-user-checkins/delete"))],
    session: Annotated[Session, Depends(get_db)],
) -> NonUserDeleted:
    count = service.delete_non_user(
        session, principal.require_user(), list(body.raw_session_ids), body.confirm,
        client_ip(request),
    )  # fmt: skip
    return NonUserDeleted(deleted=count)
