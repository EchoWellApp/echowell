"""Route lookup of the default rate limit (TRD 05 API-102; TRD 12 SEC-090; FEAT-022)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import APIRouter, FastAPI

from backend.core.rate_limit import find_route_handler

pytestmark = pytest.mark.unit


def _scope(method: str, path: str) -> dict[str, Any]:
    return {"type": "http", "method": method, "path": path, "root_path": "", "query_string": b"",
            "headers": []}  # fmt: skip


def _app() -> FastAPI:
    router = APIRouter(prefix="/residents")

    @router.get("")
    def list_residents() -> list[str]:
        return []

    @router.get("/{code}/notes")
    def list_notes(code: str) -> list[str]:
        return []

    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    return app


@pytest.mark.req("API-102", "SEC-090")
def test_finds_handlers_of_included_routers() -> None:
    # The default 300/minute limit is skipped when no handler is found, so an included router's
    # routes must resolve to their endpoints.
    app = _app()
    found = find_route_handler(app.routes, _scope("GET", "/api/v1/residents"))
    assert getattr(found, "__name__", None) == "list_residents"
    found = find_route_handler(app.routes, _scope("GET", "/api/v1/residents/R01/notes"))
    assert getattr(found, "__name__", None) == "list_notes"


@pytest.mark.req("API-102")
def test_no_handler_for_unknown_path_or_method() -> None:
    app = _app()
    assert find_route_handler(app.routes, _scope("GET", "/api/v1/nowhere")) is None
    assert find_route_handler(app.routes, _scope("DELETE", "/api/v1/residents")) is None
