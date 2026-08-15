from __future__ import annotations

import re
import threading
import time
from collections import defaultdict


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _safe_route(value: str) -> str:
    """Keep metric labels bounded even when a framework route is unavailable."""

    normalized = re.sub(r"/[0-9a-fA-F-]{16,}", "/:id", value)
    normalized = re.sub(r"/\d+", "/:number", normalized)
    return normalized[:160]


class MetricsRegistry:
    """Small in-process Prometheus registry with deliberately bounded labels."""

    def __init__(self) -> None:
        self._started_at = time.monotonic()
        self._lock = threading.Lock()
        self._http_requests: defaultdict[tuple[str, str, str], int] = defaultdict(int)
        self._http_duration: defaultdict[tuple[str, str], list[float]] = defaultdict(
            lambda: [0.0, 0.0]
        )
        self._rate_limit_rejections: defaultdict[str, int] = defaultdict(int)
        self._provider_failovers: defaultdict[str, int] = defaultdict(int)
        self._websocket_rejections: defaultdict[str, int] = defaultdict(int)
        self._stream_reconnects = 0
        self._gauges: dict[str, float] = {}

    def observe_http(
        self, method: str, route: str, status_code: int, duration_seconds: float
    ) -> None:
        normalized_route = _safe_route(route)
        status_class = f"{status_code // 100}xx"
        with self._lock:
            self._http_requests[(method.upper(), normalized_route, status_class)] += 1
            aggregate = self._http_duration[(method.upper(), normalized_route)]
            aggregate[0] += 1
            aggregate[1] += max(0.0, duration_seconds)

    def record_rate_limit_rejection(self, scope: str) -> None:
        with self._lock:
            self._rate_limit_rejections[scope[:48]] += 1

    def record_provider_failover(self, capability: str) -> None:
        with self._lock:
            self._provider_failovers[capability[:48]] += 1

    def record_stream_reconnect(self) -> None:
        with self._lock:
            self._stream_reconnects += 1

    def record_websocket_rejection(self, reason: str) -> None:
        with self._lock:
            self._websocket_rejections[reason[:48]] += 1

    def set_gauge(self, name: str, value: int | float) -> None:
        if not re.fullmatch(r"[a-zA-Z_:][a-zA-Z0-9_:]*", name):
            raise ValueError("invalid Prometheus gauge name")
        with self._lock:
            self._gauges[name] = float(value)

    @property
    def uptime_seconds(self) -> float:
        return max(0.0, time.monotonic() - self._started_at)

    def render(self) -> str:
        with self._lock:
            requests = dict(self._http_requests)
            durations = {key: tuple(value) for key, value in self._http_duration.items()}
            rate_limits = dict(self._rate_limit_rejections)
            failovers = dict(self._provider_failovers)
            websocket_rejections = dict(self._websocket_rejections)
            reconnects = self._stream_reconnects
            gauges = dict(self._gauges)

        lines = [
            "# HELP aurum_process_uptime_seconds API process uptime.",
            "# TYPE aurum_process_uptime_seconds gauge",
            f"aurum_process_uptime_seconds {self.uptime_seconds:.6f}",
            "# HELP aurum_http_requests_total Completed HTTP requests.",
            "# TYPE aurum_http_requests_total counter",
        ]
        for (method, route, status_class), count in sorted(requests.items()):
            lines.append(
                "aurum_http_requests_total"
                f'{{method="{_escape_label(method)}",route="{_escape_label(route)}",'
                f'status_class="{status_class}"}} {count}'
            )
        lines.extend(
            [
                "# HELP aurum_http_request_duration_seconds Request-duration summary.",
                "# TYPE aurum_http_request_duration_seconds summary",
            ]
        )
        for (method, route), (duration_count, duration_total) in sorted(durations.items()):
            labels = f'method="{_escape_label(method)}",route="{_escape_label(route)}"'
            lines.append(
                f"aurum_http_request_duration_seconds_count{{{labels}}} {int(duration_count)}"
            )
            lines.append(
                f"aurum_http_request_duration_seconds_sum{{{labels}}} {duration_total:.6f}"
            )
        lines.extend(
            [
                "# HELP aurum_rate_limit_rejections_total Rejected requests by bounded scope.",
                "# TYPE aurum_rate_limit_rejections_total counter",
            ]
        )
        for scope, count in sorted(rate_limits.items()):
            lines.append(
                f'aurum_rate_limit_rejections_total{{scope="{_escape_label(scope)}"}} {count}'
            )
        lines.extend(
            [
                "# HELP aurum_provider_failovers_total Provider failovers by capability.",
                "# TYPE aurum_provider_failovers_total counter",
            ]
        )
        for capability, count in sorted(failovers.items()):
            lines.append(
                "aurum_provider_failovers_total"
                f'{{capability="{_escape_label(capability)}"}} {count}'
            )
        lines.extend(
            [
                "# HELP aurum_market_stream_reconnects_total Market-stream reconnect attempts.",
                "# TYPE aurum_market_stream_reconnects_total counter",
                f"aurum_market_stream_reconnects_total {reconnects}",
                "# HELP aurum_websocket_rejections_total Rejected WebSocket connections or frames.",
                "# TYPE aurum_websocket_rejections_total counter",
            ]
        )
        for reason, count in sorted(websocket_rejections.items()):
            lines.append(
                f'aurum_websocket_rejections_total{{reason="{_escape_label(reason)}"}} {count}'
            )
        for name, value in sorted(gauges.items()):
            lines.extend((f"# TYPE {name} gauge", f"{name} {value:g}"))
        return "\n".join(lines) + "\n"
