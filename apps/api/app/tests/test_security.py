from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    new_opaque_token,
    token_digest,
    verify_password,
)


def test_argon2_password_hash_and_access_claims() -> None:
    password = "a-long-production-password"
    password_hash = hash_password(password)
    assert password not in password_hash
    assert verify_password(password, password_hash)
    assert not verify_password("incorrect-password", password_hash)

    settings = Settings(
        environment="test", jwt_secret=SecretStr("test-secret-with-more-than-32-bytes")
    )
    user_id = uuid4()
    token, expires_at = create_access_token(user_id, "USER", settings)
    claims = decode_access_token(token, settings)
    assert claims.user_id == user_id
    assert claims.role == "USER"
    assert claims.expires_at == expires_at.replace(microsecond=0)


def test_refresh_tokens_are_stored_as_digests() -> None:
    token = new_opaque_token()
    digest = token_digest(token)
    assert token not in digest
    assert len(digest) == 64


def test_live_mode_is_fail_closed_without_provider() -> None:
    with pytest.raises(ValueError, match="LIVE_PROVIDER_ENABLED"):
        Settings(data_mode="live", live_provider_enabled=False)
