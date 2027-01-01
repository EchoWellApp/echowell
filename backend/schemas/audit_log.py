"""Activity record DTOs (TRD 12 SEC-105)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from backend.schemas.common import PageMeta, ResponseModel

ActivityKind = Literal["people", "sign_in", "export", "deletion", "refused", "all"]


class ActivityEntry(ResponseModel):
    id: int
    occurred_at: datetime
    actor_type: Literal["user", "api_key", "system"]
    actor_name: str | None = Field(
        description="e-mail of the user, or name of the API key; null for the system"
    )
    action: str = Field(examples=["export.csv"])
    subject: str | None = Field(
        description="resident code, user e-mail or route the event is about, when it has one"
    )
    details: dict[str, Any] = Field(description="the documented keys of TRD 12 §4.12 only")


class ActivityList(PageMeta):
    items: list[ActivityEntry]
