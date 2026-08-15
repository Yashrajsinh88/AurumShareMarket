from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid4

import jwt
from pwdlib import PasswordHash

from app.core.config import Settings

password_hasher = PasswordHash.recommended()


@dataclass(frozen=True, slots=True)
class AccessClaims:
    user_id: UUID
    role: str
    expires_at: datetime
    token_id: UUID


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return password_hasher.verify(password, password_hash)


def create_access_token(user_id: UUID, role: str, settings: Settings) -> tuple[str, datetime]:
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.access_token_minutes)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "type": "access",
        "iat": now,
        "nbf": now,
        "exp": expires_at,
        "jti": str(uuid4()),
        "iss": "aurum-api",
        "aud": "aurum-web",
    }
    encoded = jwt.encode(
        payload,
        settings.jwt_secret.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    return encoded, expires_at


def decode_access_token(token: str, settings: Settings) -> AccessClaims:
    payload = jwt.decode(
        token,
        settings.jwt_secret.get_secret_value(),
        algorithms=[settings.jwt_algorithm],
        audience="aurum-web",
        issuer="aurum-api",
        options={"require": ["sub", "role", "type", "iat", "nbf", "exp", "jti"]},
    )
    if payload["type"] != "access":
        raise jwt.InvalidTokenError("unexpected token type")
    expires_at = datetime.fromtimestamp(int(payload["exp"]), tz=UTC)
    return AccessClaims(
        user_id=UUID(payload["sub"]),
        role=str(payload["role"]),
        expires_at=expires_at,
        token_id=UUID(payload["jti"]),
    )


def new_opaque_token() -> str:
    return secrets.token_urlsafe(48)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


CookieName = Literal["aurum_access", "aurum_refresh", "aurum_csrf"]
