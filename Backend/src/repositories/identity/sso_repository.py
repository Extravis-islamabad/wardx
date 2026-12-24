"""Identity providers, who is who there, sign-ins under way and one-time gateway passwords."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from src.contracts.dto.identity.sso_dto import SsoProviderDTO, SsoSignInDTO
from src.errors.exceptions import ConflictError
from src.models import GatewayPassword, SsoLink, SsoProvider, SsoSignIn, utcnow
from src.repositories.base import BaseRepository

_FIELDS = [f for f in SsoProviderDTO.__dataclass_fields__ if f != "people"]
_SIGN_IN = [getattr(SsoSignIn, f) for f in SsoSignInDTO.__dataclass_fields__]


class SsoRepository(BaseRepository):
    # ── Providers ──

    async def providers(self, *conditions) -> list[SsoProviderDTO]:
        people = (
            select(func.count(SsoLink.user_id.distinct()))
            .where(SsoLink.provider_id == SsoProvider.id)
            .correlate(SsoProvider)
            .scalar_subquery()
        )
        rows = await self._session.execute(
            select(SsoProvider, people)
            .where(*conditions)
            .order_by(func.lower(SsoProvider.name))
            .execution_options(populate_existing=True)
        )
        return [
            SsoProviderDTO(**{f: getattr(row, f) for f in _FIELDS}, people=count)
            for row, count in rows.all()
        ]

    async def provider(self, provider_id: uuid.UUID) -> SsoProviderDTO | None:
        return next(iter(await self.providers(SsoProvider.id == provider_id)), None)

    async def enabled(self) -> list[SsoProviderDTO]:
        return await self.providers(SsoProvider.enabled)

    async def save(self, provider_id: uuid.UUID | None, values: dict[str, Any]) -> uuid.UUID:
        try:
            if provider_id is None:
                row = SsoProvider(**values)
                self._session.add(row)
                await self._session.flush()
                return row.id
            await self._session.execute(
                update(SsoProvider).where(SsoProvider.id == provider_id).values(**values)
            )
            return provider_id
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("A provider with this name already exists") from exc

    async def delete(self, provider_id: uuid.UUID) -> None:
        await self._session.execute(delete(SsoProvider).where(SsoProvider.id == provider_id))

    # ── Who is who ──

    async def linked(self, provider_id: uuid.UUID, subject: str) -> uuid.UUID | None:
        return await self._session.scalar(
            select(SsoLink.user_id).where(
                SsoLink.provider_id == provider_id, SsoLink.subject == subject
            )
        )

    async def link(self, provider_id: uuid.UUID, subject: str, user_id: uuid.UUID) -> None:
        self._session.add(SsoLink(provider_id=provider_id, subject=subject, user_id=user_id))
        await self._session.flush()

    # ── Sign-ins under way ──

    async def begun_from(self, source_ip: str | None) -> int:
        """Sign-ins from an address that still run. Drops all that are over."""
        await self._session.execute(delete(SsoSignIn).where(SsoSignIn.expires_at < func.now()))
        return await self._session.scalar(
            select(func.count()).where(SsoSignIn.source_ip == source_ip)
        )

    async def begin(self, **values: Any) -> None:
        self._session.add(SsoSignIn(**values))
        await self._session.flush()

    async def _take(self, *conditions, **values: Any) -> SsoSignInDTO | None:
        row = (
            await self._session.execute(
                update(SsoSignIn).where(*conditions).values(**values).returning(*_SIGN_IN)
            )
        ).one_or_none()
        return SsoSignInDTO(*row) if row else None

    async def returned(self, state_hash: str) -> SsoSignInDTO | None:
        """The sign-in the provider answers; each is answered once."""
        return await self._take(
            SsoSignIn.state_hash == state_hash,
            SsoSignIn.returned_at.is_(None),
            SsoSignIn.expires_at > func.now(),
            returned_at=func.now(),
        )

    async def outcome(self, sign_in_id: uuid.UUID, lasts: timedelta, **values: Any) -> None:
        await self._session.execute(
            update(SsoSignIn)
            .where(SsoSignIn.id == sign_in_id)
            .values(expires_at=utcnow() + lasts, **values)
        )

    async def finished(self, code_hash: str) -> SsoSignInDTO | None:
        """What a browser that came back collects; once."""
        row = (
            await self._session.execute(
                delete(SsoSignIn)
                .where(SsoSignIn.code_hash == code_hash, SsoSignIn.expires_at > func.now())
                .returning(*_SIGN_IN)
            )
        ).one_or_none()
        return SsoSignInDTO(*row) if row else None

    # ── One-time passwords for the SSH gateway ──

    async def add_password(
        self, password_hash: str, user_id: uuid.UUID, source_ip: str | None, until: datetime
    ) -> None:
        """Replaces the one this person had."""
        await self._session.execute(
            delete(GatewayPassword).where(
                (GatewayPassword.user_id == user_id) | (GatewayPassword.expires_at < func.now())
            )
        )
        self._session.add(
            GatewayPassword(
                password_hash=password_hash,
                user_id=user_id,
                source_ip=source_ip,
                expires_at=until,
            )
        )
        await self._session.flush()

    async def take_password(self, password_hash: str) -> tuple[uuid.UUID, str | None] | None:
        row = (
            await self._session.execute(
                delete(GatewayPassword)
                .where(
                    GatewayPassword.password_hash == password_hash,
                    GatewayPassword.expires_at > func.now(),
                )
                .returning(GatewayPassword.user_id, GatewayPassword.source_ip)
            )
        ).one_or_none()
        return (row[0], row[1]) if row else None
