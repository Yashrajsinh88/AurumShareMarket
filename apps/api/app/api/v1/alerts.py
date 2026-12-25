from __future__ import annotations

from typing import cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.api.dependencies import get_current_user, require_csrf
from app.models.user import User
from app.schemas.alerts import (
    AlertEvent,
    AlertEventFeed,
    AlertEventSummary,
    AlertSeverity,
    AlertSourceType,
    AlertStatus,
)
from app.services.alerts import AlertCenterService, AlertTransitionConflict

router = APIRouter(prefix="/alerts", tags=["alert center"])


def _service(request: Request) -> AlertCenterService:
    return cast(AlertCenterService, request.app.state.alert_center_service)


@router.get("", response_model=AlertEventFeed)
async def feed(
    request: Request,
    source_type: AlertSourceType | None = None,
    alert_status: AlertStatus | None = Query(default=None, alias="status"),
    instrument: str | None = Query(default=None, max_length=64),
    severity: AlertSeverity | None = None,
    limit: int | None = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0, le=100_000),
    _user: User = Depends(get_current_user),
) -> AlertEventFeed:
    return await _service(request).feed(
        source_type=source_type,
        status=alert_status,
        instrument=instrument,
        severity=severity,
        limit=limit,
        offset=offset,
    )


@router.get("/summary", response_model=AlertEventSummary)
async def summary(request: Request, _user: User = Depends(get_current_user)) -> AlertEventSummary:
    return await _service(request).summary()


@router.post(
    "/{alert_id}/acknowledge", response_model=AlertEvent, dependencies=[Depends(require_csrf)]
)
async def acknowledge(
    alert_id: UUID,
    request: Request,
    _user: User = Depends(get_current_user),
) -> AlertEvent:
    try:
        return await _service(request).acknowledge(
            alert_id,
            actor_user_id=_user.id,
            request_id=getattr(request.state, "request_id", None),
            ip_address=request.client.host if request.client else None,
        )
    except AlertTransitionConflict as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Alert event was not found.",
        ) from exc


@router.post("/{alert_id}/dismiss", response_model=AlertEvent, dependencies=[Depends(require_csrf)])
async def dismiss(
    alert_id: UUID,
    request: Request,
    _user: User = Depends(get_current_user),
) -> AlertEvent:
    try:
        return await _service(request).dismiss(
            alert_id,
            actor_user_id=_user.id,
            request_id=getattr(request.state, "request_id", None),
            ip_address=request.client.host if request.client else None,
        )
    except AlertTransitionConflict as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Alert event was not found.",
        ) from exc
