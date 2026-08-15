from __future__ import annotations

import re
import time
from uuid import uuid4

import structlog
from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings
from app.observability.metrics import MetricsRegistry
from app.services.rate_limit import RateLimiter

logger = structlog.get_logger(__name__)


class RequestBodyTooLargeError(Exception):
    pass


class RequestBodyLimitMiddleware:
    """Bound streamed request bodies, including requests without Content-Length."""

    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        self._app = app
        self._max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not str(scope.get("path", "")).startswith("/api/v1/"):
            await self._app(scope, receive, send)
            return
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self._max_bytes:
                    raise RequestBodyTooLargeError
            return message

        try:
            await self._app(scope, limited_receive, send)
        except RequestBodyTooLargeError:
            state = scope.get("state", {})
            response = JSONResponse(
                status_code=413,
                content={
                    "type": "about:blank",
                    "title": "Request body too large",
                    "status": 413,
                    "detail": "The request exceeds the configured API body limit.",
                    "request_id": state.get("request_id") if isinstance(state, dict) else None,
                },
            )
            await response(scope, receive, send)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, *, production: bool) -> None:
        super().__init__(app)
        self._production = production

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        response.headers["Cache-Control"] = "no-store"
        if self._production:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response


class RequestContextMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, *, metrics: MetricsRegistry) -> None:
        super().__init__(app)
        self._metrics = metrics

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        supplied_request_id = request.headers.get("x-request-id", "")
        request_id = (
            supplied_request_id
            if re.fullmatch(r"[A-Za-z0-9._-]{1,128}", supplied_request_id)
            else str(uuid4())
        )
        request.state.request_id = request_id
        started = time.perf_counter()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        response: Response | None = None
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            duration_seconds = time.perf_counter() - started
            duration_ms = round(duration_seconds * 1000, 2)
            route_path = request.url.path
            self._metrics.observe_http(request.method, route_path, status_code, duration_seconds)
            await logger.ainfo(
                "http_request",
                method=request.method,
                path=route_path,
                status_code=status_code,
                duration_ms=duration_ms,
            )
            structlog.contextvars.clear_contextvars()


class APIGuardMiddleware(BaseHTTPMiddleware):
    """Enforce direct-API body and request-rate limits in addition to the edge proxy."""

    def __init__(self, app: ASGIApp, *, settings: Settings, metrics: MetricsRegistry) -> None:
        super().__init__(app)
        self._settings = settings
        self._metrics = metrics

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not request.url.path.startswith("/api/v1/"):
            return await call_next(request)
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                too_large = int(content_length) > self._settings.max_request_body_bytes
            except ValueError:
                too_large = True
            if too_large:
                return self._problem(
                    request,
                    status_code=413,
                    title="Request body too large",
                    detail="The request exceeds the configured API body limit.",
                )

        limiter: RateLimiter = request.app.state.rate_limiter
        client_ip = request.client.host[:64] if request.client else "unknown"
        result = await limiter.check(
            f"api:{client_ip}",
            self._settings.api_rate_limit,
            self._settings.api_rate_window_seconds,
        )
        response: Response
        if not result.allowed:
            self._metrics.record_rate_limit_rejection("api")
            response = self._problem(
                request,
                status_code=429,
                title="Request rate exceeded",
                detail="Too many API requests were received. Retry after the indicated delay.",
            )
            response.headers["Retry-After"] = str(result.retry_after_seconds)
        else:
            response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(result.limit)
        response.headers["X-RateLimit-Remaining"] = str(result.remaining)
        response.headers["X-RateLimit-Backend"] = result.backend
        return response

    @staticmethod
    def _problem(request: Request, *, status_code: int, title: str, detail: str) -> JSONResponse:
        return JSONResponse(
            status_code=status_code,
            content={
                "type": "about:blank",
                "title": title,
                "status": status_code,
                "detail": detail,
                "request_id": getattr(request.state, "request_id", None),
            },
        )
