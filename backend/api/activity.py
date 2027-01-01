"""`GET /api/v1/audit-logs`: the activity record, read only, for admins signed in with a passkey
(TRD 12 SEC-105). There is no route that changes or deletes an entry."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.api.deps import (
    Pagination,
    Principal,
    authorize,
    get_db,
    get_pagination,
    get_read_context,
)
from backend.api.responses import errors
from backend.schemas.audit_log import ActivityKind, ActivityList
from backend.services import activity_service
from backend.services.resident_service import ReadContext

router = APIRouter(tags=["users"])


@router.get(
    "/audit-logs", response_model=ActivityList, operation_id="listActivity",
    responses=errors(401, 403, 422),
)  # fmt: skip
def list_activity(
    _: Annotated[Principal, Depends(authorize("GET /audit-logs"))],
    session: Annotated[Session, Depends(get_db)],
    ctx: Annotated[ReadContext, Depends(get_read_context)],
    page: Annotated[Pagination, Depends(get_pagination)],
    kind: ActivityKind = "people",
) -> ActivityList:
    items, total = activity_service.list_activity(
        session, kind=kind, limit=page.limit, offset=page.offset
    )
    return ActivityList.model_validate(
        {"meta": ctx.meta, "items": items, "total": total, "limit": page.limit,
         "offset": page.offset}
    )  # fmt: skip
