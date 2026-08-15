from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, require_admin
from app.core.config import Settings, get_settings
from app.db.session import get_db_session
from app.models.audit import AuditLog
from app.models.user import User
from app.schemas.health import DataSourceHealthRead, SystemHealthResponse
from app.schemas.operations import AuditLogPage, AuditLogRead, RuntimeHealth
from app.services.health import list_source_health
from app.services.operations import RuntimeHealthMonitor

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/data-health", response_model=SystemHealthResponse)
async def data_health(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
    _user: User = Depends(get_current_user),
) -> SystemHealthResponse:
    sources = await list_source_health(session)
    runtime = await _runtime(request, settings)
    return SystemHealthResponse(
        status="DEMO" if settings.data_mode == "demo" else "OPERATIONAL",
        data_mode=settings.data_mode,
        websocket_connections=request.app.state.websocket_hub.connection_count,
        sources=[DataSourceHealthRead.model_validate(source) for source in sources],
        runtime=runtime,
    )


@router.get("/runtime", response_model=RuntimeHealth)
async def runtime_status(
    request: Request,
    settings: Settings = Depends(get_settings),
    _user: User = Depends(get_current_user),
) -> RuntimeHealth:
    return await _runtime(request, settings)


@router.get("/audit-logs", response_model=AuditLogPage)
async def audit_logs(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
    _admin: User = Depends(require_admin),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=500),
) -> AuditLogPage:
    bounded_limit = min(limit, settings.audit_log_page_limit)
    total = int(await session.scalar(select(func.count(AuditLog.id))) or 0)
    records = list(
        (
            await session.scalars(
                select(AuditLog)
                .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                .offset(offset)
                .limit(bounded_limit)
            )
        ).all()
    )
    consumed = offset + len(records)
    return AuditLogPage(
        as_of=datetime.now(UTC),
        total=total,
        offset=offset,
        limit=bounded_limit,
        next_offset=consumed if consumed < total else None,
        items=[AuditLogRead.model_validate(record) for record in records],
    )


async def _runtime(request: Request, settings: Settings) -> RuntimeHealth:
    del settings
    monitor: RuntimeHealthMonitor = request.app.state.runtime_health_monitor
    return await monitor.snapshot()
