from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

import pytest

from app.workers import celery_app as worker_module


def test_async_worker_jobs_dispose_loop_bound_database_resources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle: list[tuple[str, int]] = []

    async def job() -> str:
        lifecycle.append(("job", id(asyncio.get_running_loop())))
        return "completed"

    async def dispose() -> None:
        lifecycle.append(("dispose", id(asyncio.get_running_loop())))

    monkeypatch.setattr(worker_module, "close_database", dispose)

    assert worker_module._run_async_job(job) == "completed"
    assert worker_module._run_async_job(job) == "completed"
    assert [event for event, _ in lifecycle] == ["job", "dispose", "job", "dispose"]
    assert lifecycle[0][1] == lifecycle[1][1]
    assert lifecycle[2][1] == lifecycle[3][1]


def test_async_worker_jobs_dispose_database_resources_after_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    disposed = False

    async def failing_job() -> None:
        raise RuntimeError("job failed")

    async def dispose() -> None:
        nonlocal disposed
        disposed = True

    monkeypatch.setattr(worker_module, "close_database", dispose)

    job: Callable[[], Awaitable[None]] = failing_job
    with pytest.raises(RuntimeError, match="job failed"):
        worker_module._run_async_job(job)
    assert disposed
