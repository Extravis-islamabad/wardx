"""Security keys (iam.security_keys) and their challenges (iam.key_challenges)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError

from src.contracts.dto.identity.mfa_dto import SecurityKeyDTO
from src.errors.exceptions import ConflictError
from src.models import KeyChallenge, SecurityKey, utcnow
from src.repositories.base import BaseRepository

_FIELDS = SecurityKeyDTO.__dataclass_fields__


class SecurityKeyRepository(BaseRepository):
    async def of(self, user_id: uuid.UUID) -> Sequence[SecurityKeyDTO]:
        rows = await self._session.scalars(
            select(SecurityKey)
            .where(SecurityKey.user_id == user_id)
            .order_by(SecurityKey.created_at)
            .execution_options(populate_existing=True)
        )
        return [SecurityKeyDTO(**{f: getattr(row, f) for f in _FIELDS}) for row in rows]

    async def add(self, **values: Any) -> None:
        self._session.add(SecurityKey(**values))
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("This key is already in use") from exc

    async def used(self, key_id: uuid.UUID, count: int) -> bool:
        """Record a use. False if the key's counter went back: a copy of it is about.
        Keys that keep no counter always say 0."""
        done = await self._session.execute(
            update(SecurityKey)
            .where(
                SecurityKey.id == key_id,
                or_(
                    SecurityKey.sign_count < count,
                    (SecurityKey.sign_count == 0) & (count == 0),
                ),
            )
            .values(sign_count=count, last_used_at=utcnow())
        )
        return done.rowcount == 1

    async def remove(self, user_id: uuid.UUID, key_id: uuid.UUID | None = None) -> None:
        """One key, or all of the user's."""
        conditions = [SecurityKey.user_id == user_id]
        if key_id is not None:
            conditions.append(SecurityKey.id == key_id)
        await self._session.execute(delete(SecurityKey).where(*conditions))

    async def ask(
        self,
        user_id: uuid.UUID,
        purpose: str,
        origin: str,
        state: dict[str, Any],
        until: datetime,
    ) -> uuid.UUID:
        await self._session.execute(
            delete(KeyChallenge).where(KeyChallenge.expires_at < func.now())
        )
        row = KeyChallenge(
            user_id=user_id, purpose=purpose, origin=origin, state=state, expires_at=until
        )
        self._session.add(row)
        await self._session.flush()
        return row.id

    async def answered(
        self, challenge_id: uuid.UUID, user_id: uuid.UUID, purpose: str
    ) -> tuple[str, dict[str, Any]] | None:
        """(origin, state) of a challenge that is still open; it is used up."""
        row = (
            await self._session.execute(
                delete(KeyChallenge)
                .where(
                    KeyChallenge.id == challenge_id,
                    KeyChallenge.user_id == user_id,
                    KeyChallenge.purpose == purpose,
                    KeyChallenge.expires_at > func.now(),
                )
                .returning(KeyChallenge.origin, KeyChallenge.state)
            )
        ).one_or_none()
        return (row.origin, row.state) if row else None
