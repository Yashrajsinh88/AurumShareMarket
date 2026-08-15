from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.v1.auth import router as auth_router
from app.core.config import Settings, get_settings
from app.db.session import get_db_session
from app.observability.metrics import MetricsRegistry
from app.services.rate_limit import RateLimiter


@pytest.mark.asyncio
async def test_auth_cookies_csrf_and_logout_are_enforced_over_http(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    settings = Settings(
        environment="test",
        jwt_secret=SecretStr("TestJwt_2026_B7rN2wQ9xL4sT8vK6mP3"),
        cookie_secure=False,
        cookie_samesite="strict",
    )
    application = FastAPI()
    application.state.rate_limiter = RateLimiter(None)
    application.state.metrics = MetricsRegistry()
    application.include_router(auth_router, prefix="/api/v1")

    async def session_override() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    application.dependency_overrides[get_db_session] = session_override
    application.dependency_overrides[get_settings] = lambda: settings

    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        credentials = {
            "email": "http-security@example.com",
            "password": "HttpSecurity-2026!",
        }
        registered = await client.post("/api/v1/auth/register", json=credentials)
        assert registered.status_code == 201
        csrf_token = registered.json()["csrf_token"]
        set_cookie_headers = registered.headers.get_list("set-cookie")
        assert len(set_cookie_headers) == 3
        assert all("SameSite=strict" in header for header in set_cookie_headers)
        assert any(
            "aurum_access=" in header and "HttpOnly" in header for header in set_cookie_headers
        )
        assert any(
            "aurum_refresh=" in header and "HttpOnly" in header for header in set_cookie_headers
        )
        assert any(
            "aurum_csrf=" in header and "HttpOnly" not in header for header in set_cookie_headers
        )

        assert (await client.get("/api/v1/auth/me")).status_code == 200
        assert (await client.post("/api/v1/auth/logout")).status_code == 403

        logged_out = await client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_token})
        assert logged_out.status_code == 200
        assert logged_out.json() == {"message": "signed out"}
        assert (await client.get("/api/v1/auth/me")).status_code == 401

        denied = await client.post(
            "/api/v1/auth/login",
            json={**credentials, "password": "incorrect-password"},
        )
        assert denied.status_code == 401
