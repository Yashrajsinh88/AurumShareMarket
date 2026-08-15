from __future__ import annotations

import argparse
import asyncio
import json
import secrets
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import httpx
import websockets


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    status: str
    detail: str


class SmokeFailure(RuntimeError):
    pass


def _expect_status(response: httpx.Response, expected: int, name: str) -> Any:
    if response.status_code != expected:
        raise SmokeFailure(
            f"{name}: expected HTTP {expected}, received {response.status_code}"
        )
    if not response.content:
        return None
    return response.json()


def _cookie_header(client: httpx.Client) -> str:
    return "; ".join(f"{name}={value}" for name, value in client.cookies.items())


async def _check_websocket(base_url: str, cookie_header: str) -> str:
    parsed = urlsplit(base_url)
    scheme = "wss" if parsed.scheme == "https" else "ws"
    websocket_url = urlunsplit(
        (scheme, parsed.netloc, "/ws/v1/markets", "symbols=XAUUSD", "")
    )
    async with websockets.connect(
        websocket_url,
        additional_headers={"Cookie": cookie_header},
        open_timeout=20,
        close_timeout=10,
    ) as websocket:
        ready = json.loads(await asyncio.wait_for(websocket.recv(), timeout=20))
        if ready.get("type") != "connection.ready":
            raise SmokeFailure("websocket: connection.ready frame was not received")
        await websocket.send(json.dumps({"type": "ping", "sequence": 17}))
        saw_pong = False
        saw_market_update = False
        deadline = asyncio.get_running_loop().time() + 20
        while asyncio.get_running_loop().time() < deadline:
            timeout = max(0.1, deadline - asyncio.get_running_loop().time())
            frame = json.loads(
                await asyncio.wait_for(websocket.recv(), timeout=timeout)
            )
            if frame.get("type") == "pong":
                if frame.get("sequence") != 17:
                    raise SmokeFailure("websocket: pong sequence mismatch")
                saw_pong = True
            elif frame.get("type") in {"quote.update", "candle.update"}:
                saw_market_update = True
            if saw_pong and saw_market_update:
                return str(ready.get("payload", {}).get("data_mode", "unknown"))
        raise SmokeFailure(
            "websocket: timed out before receiving ping/pong and a market update"
        )


def run(base_url: str) -> list[Check]:
    checks: list[Check] = []
    credentials = {
        "email": f"runtime-smoke-{uuid4().hex}@example.com",
        "password": f"Runtime-{secrets.token_urlsafe(24)}",
    }
    with httpx.Client(
        base_url=base_url.rstrip("/"),
        timeout=httpx.Timeout(60),
        follow_redirects=False,
        headers={"User-Agent": "aurum-runtime-smoke/1.0"},
    ) as client:
        live = _expect_status(client.get("/health/live"), 200, "liveness")
        checks.append(Check("liveness", "VERIFIED", str(live.get("status", "ok"))))
        ready = _expect_status(client.get("/health/ready"), 200, "readiness")
        checks.append(Check("readiness", "VERIFIED", str(ready.get("status", "ready"))))

        registration_response = client.post("/api/v1/auth/register", json=credentials)
        registration = _expect_status(registration_response, 201, "registration")
        csrf = registration["csrf_token"]
        set_cookie = registration_response.headers.get_list("set-cookie")
        if not any(
            "aurum_access=" in item and "HttpOnly" in item for item in set_cookie
        ):
            raise SmokeFailure("registration: access cookie is not HttpOnly")
        if not all("samesite=lax" in item.casefold() for item in set_cookie):
            raise SmokeFailure("registration: auth cookies do not use SameSite=Lax")
        checks.append(Check("registration_and_cookie_policy", "VERIFIED", "HTTP 201"))

        current_user = _expect_status(
            client.get("/api/v1/auth/me"), 200, "authenticated REST"
        )
        if current_user.get("email") != credentials["email"]:
            raise SmokeFailure("authenticated REST: identity mismatch")
        checks.append(Check("authenticated_rest", "VERIFIED", "GET /auth/me HTTP 200"))

        _expect_status(client.post("/api/v1/auth/logout"), 403, "CSRF rejection")
        checks.append(
            Check("csrf_rejection", "VERIFIED", "missing token rejected with HTTP 403")
        )

        endpoint_checks = {
            "market_catalog": "/api/v1/markets",
            "instruments": "/api/v1/instruments",
            "gold_state": "/api/v1/gold/state",
            "india_state": "/api/v1/india/state",
            "scanner_summary": "/api/v1/setups/summary",
            "structure": "/api/v1/structure/XAUUSD",
            "why_moved": "/api/v1/why-moved/XAUUSD",
            "data_health": "/api/v1/system/data-health",
        }
        payloads: dict[str, Any] = {}
        for name, path in endpoint_checks.items():
            payloads[name] = _expect_status(client.get(path), 200, name)
            checks.append(Check(name, "VERIFIED", f"GET {path} HTTP 200"))
        if payloads["market_catalog"].get("data_mode") != "demo":
            raise SmokeFailure("market catalog: runtime is not explicitly in demo mode")

        capabilities = _expect_status(
            client.get("/api/v1/ai/capabilities"), 200, "AI capabilities"
        )
        ai_response = _expect_status(
            client.post(
                "/api/v1/ai/chat",
                headers={"X-CSRF-Token": csrf},
                json={"question": "Why did gold move?", "symbol": "XAUUSD"},
            ),
            200,
            "AI deterministic fallback",
        )
        if capabilities.get("generation_mode") != "DETERMINISTIC":
            raise SmokeFailure("AI capabilities: deterministic fallback is not active")
        if ai_response.get("generation_mode") != "DETERMINISTIC":
            raise SmokeFailure("AI response: deterministic fallback is not active")
        checks.append(
            Check(
                "ai_fallback",
                "VERIFIED",
                f"DETERMINISTIC/{ai_response.get('provider_status', 'UNKNOWN')}",
            )
        )

        websocket_mode = asyncio.run(_check_websocket(base_url, _cookie_header(client)))
        if websocket_mode != "demo":
            raise SmokeFailure("websocket: runtime is not explicitly in demo mode")
        checks.append(
            Check(
                "authenticated_websocket",
                "VERIFIED",
                "ready/ping/pong plus market update in demo mode",
            )
        )

        _expect_status(
            client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf}),
            200,
            "logout",
        )
        _expect_status(client.get("/api/v1/auth/me"), 401, "post-logout access")
        login = _expect_status(
            client.post("/api/v1/auth/login", json=credentials), 200, "login"
        )
        _expect_status(
            client.post(
                "/api/v1/auth/logout",
                headers={"X-CSRF-Token": login["csrf_token"]},
            ),
            200,
            "final logout",
        )
        checks.append(
            Check("login_logout", "VERIFIED", "session revoked and reissued correctly")
        )
    return checks


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Aurum live-stack runtime smoke verification"
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    args = parser.parse_args()
    try:
        checks = run(args.base_url)
    except (SmokeFailure, httpx.HTTPError, TimeoutError, OSError) as exc:
        print(json.dumps({"status": "FAILED", "error": str(exc)}, indent=2))
        return 1
    print(
        json.dumps(
            {"status": "VERIFIED", "checks": [asdict(check) for check in checks]},
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
