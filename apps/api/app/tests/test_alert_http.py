from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import uuid4

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.v1.alerts import router as alert_router
from app.api.v1.auth import router as auth_router
from app.core.config import Settings, get_settings
from app.core.middleware import RequestContextMiddleware
from app.db.session import get_db_session
from app.models.audit import AuditLog
from app.observability.metrics import MetricsRegistry
from app.schemas.alerts import AlertSeverity, AlertSourceType
from app.services.alerts import AlertCenterService
from app.services.rate_limit import RateLimiter


async def test_alert_center_http_auth_csrf_actions_and_audit(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    service = AlertCenterService(session_factory, page_limit=10)
    created = await service.raise_alert(
        AlertSourceType.SETUP,
        reference_id=uuid4(),
        alert_type="SETUP_READY",
        severity=AlertSeverity.HIGH,
        instrument="XAUUSD",
        title="Gold setup ready",
        message="Setup reached READY.",
    )
    settings = Settings(
        environment="test",
        cookie_secure=False,
        jwt_secret=SecretStr("AlertTest_2026_B7rN2wQ9xL4sT8vK6mP3"),
    )
    app = FastAPI()
    app.add_middleware(RequestContextMiddleware, metrics=MetricsRegistry())
    app.include_router(alert_router, prefix="/api/v1")
    app.include_router(auth_router, prefix="/api/v1")
    app.state.alert_center_service = service
    app.state.rate_limiter = RateLimiter(None)
    app.state.metrics = MetricsRegistry()

    async def session_override() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = session_override
    app.dependency_overrides[get_settings] = lambda: settings
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/api/v1/alerts")).status_code == 401
        assert (await client.get("/api/v1/alerts/summary")).status_code == 401
        registered = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "alert-operator@example.com",
                "password": "AlertSecurity-2026!",
            },
        )
        assert registered.status_code == 201
        token = registered.json()["csrf_token"]
        user = (await client.get("/api/v1/auth/me")).json()
        feed = await client.get("/api/v1/alerts", params={"limit": 500})
        assert feed.status_code == 200
        assert feed.json()["total"] == 1
        assert feed.json()["limit"] == 10
        assert feed.json()["alerts"][0]["id"] == created.id
        assert feed.json()["alerts"][0]["freshness"] == "UNAVAILABLE"
        for filters in ({"source_type": "NEWS"}, {"severity": "LOW"}, {"offset": 1}):
            assert (await client.get("/api/v1/alerts", params=filters)).json()["alerts"] == []
        assert (
            await client.get("/api/v1/alerts", params={"severity": "URGENT"})
        ).status_code == 422
        assert (await client.get("/api/v1/alerts/summary")).json()["active"] == 1
        for action in ("acknowledge", "dismiss"):
            url = f"/api/v1/alerts/{created.id}/{action}"
            assert (await client.post(url)).status_code == 403
            assert (await client.post(url, headers={"X-CSRF-Token": "wrong"})).status_code == 403
        headers = {"X-CSRF-Token": token, "X-Request-ID": "alert-action-test"}
        ack = await client.post(f"/api/v1/alerts/{created.id}/acknowledge", headers=headers)
        assert ack.status_code == 200
        assert ack.json()["status"] == "ACKNOWLEDGED"
        assert (
            await client.post(f"/api/v1/alerts/{created.id}/acknowledge", headers=headers)
        ).status_code == 200
        dismissed = await client.post(f"/api/v1/alerts/{created.id}/dismiss", headers=headers)
        assert dismissed.status_code == 200
        assert dismissed.json()["status"] == "DISMISSED"
        assert (
            await client.post(f"/api/v1/alerts/{created.id}/acknowledge", headers=headers)
        ).status_code == 409
        assert (
            await client.post(f"/api/v1/alerts/{uuid4()}/dismiss", headers=headers)
        ).status_code == 404
        assert (
            await client.post(f"/api/v1/alerts/{uuid4()}/acknowledge", headers=headers)
        ).status_code == 404
    async with session_factory() as session:
        audit = list(
            (
                await session.scalars(
                    select(AuditLog).where(
                        AuditLog.resource_type == "alert_event",
                    )
                )
            ).all()
        )
    assert len(audit) == 2  # retries are idempotent, denied/conflicting writes never mutate
    assert {entry.action for entry in audit} == {"alerts.acknowledge", "alerts.dismiss"}
    assert all(str(entry.actor_user_id) == user["id"] for entry in audit)
    assert all(entry.request_id == "alert-action-test" for entry in audit)
    assert all(entry.outcome == "SUCCESS" for entry in audit)
