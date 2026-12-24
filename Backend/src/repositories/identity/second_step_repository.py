"""The company's own system for the second step (iam.second_step_provider)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import delete, select, update

from src.contracts.dto.identity.second_step_dto import SecondStepProviderDTO
from src.models import SecondStepProvider, utcnow
from src.repositories.base import BaseRepository

_FIELDS = SecondStepProviderDTO.__dataclass_fields__


class SecondStepRepository(BaseRepository):
    async def get(self) -> SecondStepProviderDTO | None:
        row = await self._session.scalar(
            select(SecondStepProvider).execution_options(populate_existing=True)
        )
        return SecondStepProviderDTO(**{f: getattr(row, f) for f in _FIELDS}) if row else None

    async def create(self, values: dict[str, Any]) -> uuid.UUID:
        row = SecondStepProvider(**values)
        self._session.add(row)
        await self._session.flush()
        return row.id

    async def update(self, values: dict[str, Any]) -> None:
        await self._session.execute(update(SecondStepProvider).values(**values))

    async def problem(self, text: str | None) -> None:
        await self.update({"last_problem": text, "last_problem_at": utcnow() if text else None})

    async def delete(self) -> None:
        await self._session.execute(delete(SecondStepProvider))
