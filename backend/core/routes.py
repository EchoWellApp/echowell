"""The route a request matches, across included routers (TRD 05 API-102; TRD 17 access log).

Newer FastAPI keeps each included router as one `app.routes` entry and sets `scope["route"]` to
the endpoint's own route, whose `path` lacks the include prefix (`/auth/me`, not
`/api/v1/auth/me`). `fastapi.routing.iter_route_contexts` yields every effective route with its
full path and endpoint, as FastAPI's own OpenAPI generator uses, so lookups go through it.
"""

from __future__ import annotations

from collections.abc import Sequence

from fastapi.routing import RouteContext, iter_route_contexts
from starlette.routing import BaseRoute, Match
from starlette.types import Scope


def matching_route(routes: Sequence[BaseRoute], scope: Scope) -> RouteContext | None:
    """The last effective route that fully matches `scope` (path and method), else None."""
    found = None
    for route in iter_route_contexts(routes):
        match, _ = route.matches(scope)
        if match == Match.FULL:
            found = route
    return found
