from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import (
    create_access_token,
    hash_password,
    new_csrf_token,
    new_opaque_token,
    token_digest,
    verify_password,
)
from app.models.user import AuthSession, User, UserRole
from app.schemas.auth import Credentials
from app.services.audit import AuditOutcome, add_audit_log


class AuthenticationError(ValueError):
    pass


class EmailAlreadyRegisteredError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class IssuedSession:
    user: User
    access_token: str
    refresh_token: str
    csrf_token: str
    access_expires_at: datetime
    refresh_expires_at: datetime


class AuthService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def register(
        self,
        session: AsyncSession,
        credentials: Credentials,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None = None,
    ) -> IssuedSession:
        user = User(
            email=str(credentials.email).lower(),
            password_hash=hash_password(credentials.password),
            role=UserRole.USER,
        )
        session.add(user)
        try:
            await session.flush()
        except IntegrityError as exc:
            await session.rollback()
            raise EmailAlreadyRegisteredError("email is already registered") from exc
        issued = await self._create_session(session, user, ip_address, user_agent)
        add_audit_log(
            session,
            actor_user_id=user.id,
            action="auth.register",
            resource_type="user",
            resource_id=str(user.id),
            ip_address=ip_address,
            request_id=request_id,
        )
        await session.commit()
        return issued

    async def login(
        self,
        session: AsyncSession,
        credentials: Credentials,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None = None,
    ) -> IssuedSession:
        statement = select(User).where(User.email == str(credentials.email).lower())
        user = await session.scalar(statement)
        if user is None or not verify_password(credentials.password, user.password_hash):
            raise AuthenticationError("invalid email or password")
        if not user.is_active:
            raise AuthenticationError("account is disabled")
        user.last_login_at = datetime.now(UTC)
        issued = await self._create_session(session, user, ip_address, user_agent)
        add_audit_log(
            session,
            actor_user_id=user.id,
            action="auth.login",
            resource_type="user",
            resource_id=str(user.id),
            ip_address=ip_address,
            request_id=request_id,
        )
        await session.commit()
        return issued

    async def rotate(
        self,
        session: AsyncSession,
        refresh_token: str,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None = None,
    ) -> IssuedSession:
        statement = select(AuthSession).where(
            AuthSession.refresh_token_digest == token_digest(refresh_token)
        )
        existing = await session.scalar(statement)
        now = datetime.now(UTC)
        existing_expiry = (
            existing.expires_at.replace(tzinfo=UTC)
            if existing is not None and existing.expires_at.tzinfo is None
            else existing.expires_at
            if existing is not None
            else None
        )
        if (
            existing is None
            or existing.revoked_at is not None
            or existing_expiry is None
            or existing_expiry <= now
        ):
            raise AuthenticationError("refresh session is invalid or expired")
        user = await session.get(User, existing.user_id)
        if user is None or not user.is_active:
            raise AuthenticationError("account is unavailable")
        existing.revoked_at = now
        issued = await self._create_session(session, user, ip_address, user_agent)
        replacement = await session.scalar(
            select(AuthSession).where(
                AuthSession.refresh_token_digest == token_digest(issued.refresh_token)
            )
        )
        if replacement is not None:
            existing.replaced_by_session_id = replacement.id
        add_audit_log(
            session,
            actor_user_id=user.id,
            action="auth.refresh",
            resource_type="auth_session",
            resource_id=str(existing.id),
            ip_address=ip_address,
            request_id=request_id,
        )
        await session.commit()
        return issued

    async def revoke(
        self,
        session: AsyncSession,
        refresh_token: str | None,
        *,
        ip_address: str | None = None,
        request_id: str | None = None,
    ) -> None:
        outcome = AuditOutcome.DENIED
        actor_user_id = None
        resource_id = None
        if refresh_token:
            existing = await session.scalar(
                select(AuthSession).where(
                    AuthSession.refresh_token_digest == token_digest(refresh_token)
                )
            )
            if existing is not None and existing.revoked_at is None:
                existing.revoked_at = datetime.now(UTC)
                outcome = AuditOutcome.SUCCESS
                actor_user_id = existing.user_id
                resource_id = str(existing.id)
        add_audit_log(
            session,
            actor_user_id=actor_user_id,
            action="auth.logout",
            resource_type="auth_session",
            resource_id=resource_id,
            ip_address=ip_address,
            request_id=request_id,
            outcome=outcome,
        )
        await session.commit()

    async def _create_session(
        self,
        session: AsyncSession,
        user: User,
        ip_address: str | None,
        user_agent: str | None,
    ) -> IssuedSession:
        now = datetime.now(UTC)
        refresh_token = new_opaque_token()
        refresh_expires_at = now + timedelta(days=self._settings.refresh_token_days)
        access_token, access_expires_at = create_access_token(
            user.id, user.role.value, self._settings
        )
        auth_session = AuthSession(
            user_id=user.id,
            refresh_token_digest=token_digest(refresh_token),
            created_at=now,
            expires_at=refresh_expires_at,
            ip_address=ip_address,
            user_agent=user_agent[:512] if user_agent else None,
        )
        session.add(auth_session)
        await session.flush()
        return IssuedSession(
            user=user,
            access_token=access_token,
            refresh_token=refresh_token,
            csrf_token=new_csrf_token(),
            access_expires_at=access_expires_at,
            refresh_expires_at=refresh_expires_at,
        )
