from __future__ import annotations

import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.models.audit import AuditLog
from app.models.user import AuthSession, User
from app.schemas.auth import Credentials
from app.services.auth import AuthenticationError, AuthService, EmailAlreadyRegisteredError


@pytest.mark.asyncio
async def test_registration_login_and_refresh_rotation(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    settings = Settings(
        environment="test", jwt_secret=SecretStr("test-secret-with-more-than-32-bytes")
    )
    service = AuthService(settings)
    credentials = Credentials(email="Analyst@Example.com", password="a-secure-password-123")
    async with session_factory() as session:
        registered = await service.register(session, credentials, "127.0.0.1", "pytest")
        assert registered.user.email == "analyst@example.com"
        stored_user = await session.scalar(select(User).where(User.email == "analyst@example.com"))
        assert stored_user is not None
        assert credentials.password not in stored_user.password_hash

        with pytest.raises(EmailAlreadyRegisteredError):
            await service.register(session, credentials, "127.0.0.1", "pytest")

    async with session_factory() as session:
        logged_in = await service.login(session, credentials, "127.0.0.1", "pytest")
        rotated = await service.rotate(session, logged_in.refresh_token, "127.0.0.1", "pytest")
        assert rotated.refresh_token != logged_in.refresh_token
        sessions = list((await session.scalars(select(AuthSession))).all())
        assert any(record.revoked_at is not None for record in sessions)
        audit_actions = list((await session.scalars(select(AuditLog.action))).all())
        assert {"auth.register", "auth.login", "auth.refresh"}.issubset(audit_actions)
        with pytest.raises(AuthenticationError):
            await service.rotate(session, logged_in.refresh_token, "127.0.0.1", "pytest")
