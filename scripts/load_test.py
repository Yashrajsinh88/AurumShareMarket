from __future__ import annotations

import argparse
import asyncio
import http.client
import json
import os
import ssl
import statistics
import time
from dataclasses import asdict, dataclass
from http.cookies import SimpleCookie
from urllib.parse import urlsplit


@dataclass(frozen=True, slots=True)
class LoadSummary:
    requests: int
    succeeded: int
    failed: int
    error_rate: float
    duration_seconds: float
    requests_per_second: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    status_codes: dict[int, int]


@dataclass(frozen=True, slots=True)
class HTTPResult:
    status_code: int
    body: bytes


class LoadClient:
    """Thread-backed stdlib client so the load gate has no optional runtime dependency."""

    def __init__(self, base_url: str, timeout: float) -> None:
        parsed = urlsplit(base_url.rstrip("/"))
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("base-url must be an absolute HTTP or HTTPS URL")
        self._scheme = parsed.scheme
        self._host = parsed.hostname
        self._port = parsed.port or (443 if parsed.scheme == "https" else 80)
        self._prefix = parsed.path.rstrip("/")
        self._timeout = timeout
        self._cookies: dict[str, str] = {}

    async def request(
        self, method: str, path: str, payload: dict[str, str] | None = None
    ) -> HTTPResult:
        return await asyncio.to_thread(self._request, method, path, payload)

    def _request(
        self, method: str, path: str, payload: dict[str, str] | None
    ) -> HTTPResult:
        if self._scheme == "https":
            connection: http.client.HTTPConnection = http.client.HTTPSConnection(
                self._host,
                self._port,
                timeout=self._timeout,
                context=ssl.create_default_context(),
            )
        else:
            connection = http.client.HTTPConnection(
                self._host, self._port, timeout=self._timeout
            )
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if self._cookies:
            headers["Cookie"] = "; ".join(
                f"{name}={value}" for name, value in sorted(self._cookies.items())
            )
        try:
            connection.request(
                method, f"{self._prefix}{path}", body=body, headers=headers
            )
            response = connection.getresponse()
            response_body = response.read()
            for header, value in response.getheaders():
                if header.casefold() != "set-cookie":
                    continue
                parsed_cookie = SimpleCookie()
                parsed_cookie.load(value)
                for name, morsel in parsed_cookie.items():
                    self._cookies[name] = morsel.value
            return HTTPResult(status_code=response.status, body=response_body)
        finally:
            connection.close()


def percentile(values: list[float], percentile_value: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round((len(ordered) - 1) * percentile_value)))
    return ordered[index]


def summarize(
    latencies_ms: list[float],
    statuses: list[int],
    failures: int,
    duration_seconds: float,
) -> LoadSummary:
    status_counts = {status: statuses.count(status) for status in sorted(set(statuses))}
    succeeded = sum(1 for status in statuses if 200 <= status < 400)
    total = len(statuses) + failures
    failed = total - succeeded
    return LoadSummary(
        requests=total,
        succeeded=succeeded,
        failed=failed,
        error_rate=round(failed / total if total else 0.0, 6),
        duration_seconds=round(duration_seconds, 3),
        requests_per_second=round(
            total / duration_seconds if duration_seconds else 0.0, 2
        ),
        p50_ms=round(statistics.median(latencies_ms) if latencies_ms else 0.0, 2),
        p95_ms=round(percentile(latencies_ms, 0.95), 2),
        p99_ms=round(percentile(latencies_ms, 0.99), 2),
        status_codes=status_counts,
    )


async def run(args: argparse.Namespace) -> int:
    client = LoadClient(args.base_url, args.timeout)
    ready = await client.request("GET", "/health/ready")
    if not 200 <= ready.status_code < 300:
        raise RuntimeError(f"readiness check failed with HTTP {ready.status_code}")

    email = os.getenv("AURUM_LOAD_EMAIL")
    password = os.getenv("AURUM_LOAD_PASSWORD")
    if bool(email) != bool(password):
        raise RuntimeError(
            "Set both AURUM_LOAD_EMAIL and AURUM_LOAD_PASSWORD or neither"
        )
    paths = list(args.path)
    if email and password:
        login = await client.request(
            "POST", "/api/v1/auth/login", {"email": email, "password": password}
        )
        if not 200 <= login.status_code < 300:
            raise RuntimeError(f"load-test login failed with HTTP {login.status_code}")
        if "/api/v1/system/data-health" not in paths:
            paths.append("/api/v1/system/data-health")

    semaphore = asyncio.Semaphore(args.concurrency)
    latencies_ms: list[float] = []
    statuses: list[int] = []
    failures = 0

    async def request_once(index: int) -> None:
        nonlocal failures
        path = paths[index % len(paths)]
        async with semaphore:
            started = time.perf_counter()
            try:
                response = await client.request("GET", path)
                statuses.append(response.status_code)
            except (OSError, TimeoutError, http.client.HTTPException):
                failures += 1
            finally:
                latencies_ms.append((time.perf_counter() - started) * 1000)

    started = time.perf_counter()
    await asyncio.gather(*(request_once(index) for index in range(args.requests)))
    duration = time.perf_counter() - started
    summary = summarize(latencies_ms, statuses, failures, duration)
    print(json.dumps(asdict(summary), indent=2, sort_keys=True))
    if summary.error_rate > args.max_error_rate:
        return 2
    if summary.p95_ms > args.max_p95_ms:
        return 3
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Aurum asynchronous smoke-load gate")
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument(
        "--path",
        action="append",
        default=["/health/live", "/health/ready"],
        help="GET path to exercise; may be supplied multiple times",
    )
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--max-error-rate", type=float, default=0.01)
    parser.add_argument("--max-p95-ms", type=float, default=750.0)
    args = parser.parse_args()
    if args.requests < 1 or args.concurrency < 1:
        parser.error("requests and concurrency must be positive")
    if not 0 <= args.max_error_rate <= 1:
        parser.error("max-error-rate must be between 0 and 1")
    return args


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run(parse_args())))
