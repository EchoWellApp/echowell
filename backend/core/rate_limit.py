"""Rate limits with slowapi and in-memory storage (TRD 05 API-102, API-103; TRD 12 SEC-090..SEC-093;
FEAT-022).

- `POST /auth/login`: RATE_LIMIT_LOGIN per client IP (left-most `X-Forwarded-For`).
- `POST /sessions` and `POST /ingest` together: RATE_LIMIT_INGEST per API-key hash or admin user
  id (one shared counter, TRD 10 ING-011).
- every other authenticated endpoint: 300/minute per user id (`DEFAULT_LIMIT`).
- `GET /health` and the OpenAPI document are exempt (API-112).

The configurable limits read the settings bound by `configure()` when the app is created.
The test suite empties the storage before every test (`limiter.reset()`, TRD 24 D-74).
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from typing import Any

from fastapi import Request
from fastapi.routing import iter_route_contexts
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import _should_exempt, async_check_limits
from starlette.routing import BaseRoute, Match
from starlette.types import ASGIApp, Receive, Scope, Send

from backend.core.config import Settings

DEFAULT_LIMIT = "300/minute"


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def client_address(request: Request) -> str:
    """Left-most `X-Forwarded-For` (set by the Render edge), else the socket peer (API-103)."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded and forwarded.split(",", 1)[0].strip():
        return forwarded.split(",", 1)[0].strip()
    return request.client.host if request.client else "unknown"


def _bearer(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


def user_key(request: Request) -> str:
    """User id from a verifying token; otherwise the client address."""
    from backend.services.auth_service import user_id_from_token

    token = _bearer(request)
    user_id = user_id_from_token(token, _settings(request)) if token else None
    return f"user:{user_id}" if user_id else f"ip:{client_address(request)}"


def ingest_key(request: Request) -> str:
    """API-key hash, else the admin user id (SEC-090)."""
    raw = request.headers.get("x-api-key")
    if raw:
        return "key:" + hashlib.sha256(raw.encode()).hexdigest()
    return user_key(request)


def login_key(request: Request) -> str:
    return "login:" + client_address(request)


def login_limit(key: str) -> str:
    return _current_settings.rate_limit_login


def ingest_limit(key: str) -> str:
    return _current_settings.rate_limit_ingest


limiter = Limiter(key_func=user_key, default_limits=[DEFAULT_LIMIT], storage_uri="memory://")
_current_settings: Settings


def configure(settings: Settings) -> None:
    """Bind the limits of the app being created (one app per process outside tests)."""
    global _current_settings
    _current_settings = settings


def _has_route_limit(active: Limiter, handler: object) -> bool:
    """True when the route carries its own `@limiter.limit` / `@limiter.shared_limit` decorator.

    slowapi's `_should_exempt` only looks at static decorator limits; a decorator whose limit is a
    callable (`login_limit`, `ingest_limit`) is recorded as a dynamic limit, so the middleware would
    also apply DEFAULT_LIMIT (keyed by client address for API-key callers) on top of the route's own
    limit and cap one ingest key at 300/minute instead of RATE_LIMIT_INGEST (API-102, SEC-090).
    """
    name = f"{getattr(handler, '__module__', '')}.{getattr(handler, '__name__', '')}"
    return name in active._route_limits or name in active._dynamic_route_limits


def find_route_handler(routes: list[BaseRoute], scope: Scope) -> Callable[..., Any] | None:
    """The endpoint of the route that fully matches `scope`, else None (as slowapi's
    `_find_route_handler`, which it replaces).

    In newer FastAPI an included router is one `app.routes` entry without an `endpoint`, so
    slowapi's helper finds no handler for any API route and `_should_exempt` then exempts it: the
    default limit would silently stop applying. `iter_route_contexts` yields the effective routes
    of every included router (the /api/v1 prefix applied), as FastAPI's OpenAPI generator uses.
    """
    handler: Callable[..., Any] | None = None
    for route in iter_route_contexts(routes):
        match, _ = route.matches(scope)
        endpoint = getattr(route, "endpoint", None)
        if match == Match.FULL and endpoint is not None:
            handler = endpoint
    return handler


class RateLimitMiddleware:
    """The default limit for routes without a decorator, as a pure ASGI middleware.

    Routes with their own decorator are left to it: their limit replaces the default (API-102).

    slowapi 0.1.9's `SlowAPIASGIMiddleware` re-sends `http.response.start` before every body chunk,
    which breaks streamed responses (the CSV exports); this does the same check with slowapi's own
    helpers and passes `send` through unchanged. Rate-limit headers are not enabled, so nothing is
    lost.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        app = scope["app"]
        active: Limiter = app.state.limiter
        handler = find_route_handler(app.routes, scope)
        if (
            not active.enabled
            or _should_exempt(active, handler)
            or _has_route_limit(active, handler)
        ):
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive=receive, send=send)
        error_response, _ = await async_check_limits(active, request, handler, app)
        if error_response is not None:
            await error_response(scope, receive, send)
            return
        await self.app(scope, receive, send)


def retry_after(exc: RateLimitExceeded) -> int:
    """Seconds until the limit window resets (API-098)."""
    limit = getattr(exc, "limit", None)
    item = getattr(limit, "limit", None)
    if item is None:
        return 60
    return max(1, int(item.get_expiry()))


__all__ = [
    "DEFAULT_LIMIT",
    "RateLimitMiddleware",
    "RateLimitExceeded",
    "client_address",
    "configure",
    "ingest_key",
    "ingest_limit",
    "limiter",
    "login_key",
    "login_limit",
    "retry_after",
    "user_key",
]
