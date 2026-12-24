"""Files kept with accounts (inventory.account_files)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Select, delete, select

from src.contracts.dto.inventory.account_file_dto import AccountFileDTO
from src.models import AccountFile, User
from src.repositories.base import BaseRepository


def _query() -> Select:
    return select(AccountFile, User.username).outerjoin(User, User.id == AccountFile.uploaded_by)


def _dto(row: AccountFile, by: str | None) -> AccountFileDTO:
    return AccountFileDTO(
        row.id, row.account_id, row.name, row.size, row.sha256, by, row.created_at
    )


class AccountFileRepository(BaseRepository):
    async def of_account(self, account_id: uuid.UUID) -> list[AccountFileDTO]:
        rows = await self._session.execute(
            _query().where(AccountFile.account_id == account_id).order_by(AccountFile.name)
        )
        return [_dto(*r) for r in rows]

    async def get(self, account_id: uuid.UUID, file_id: uuid.UUID) -> AccountFileDTO | None:
        """The file, if it belongs to this account."""
        row = (
            await self._session.execute(
                _query().where(AccountFile.id == file_id, AccountFile.account_id == account_id)
            )
        ).one_or_none()
        return _dto(*row) if row else None

    async def add(self, values: dict[str, Any]) -> uuid.UUID:
        row = AccountFile(**values)
        self._session.add(row)
        await self._session.flush()
        return row.id

    async def delete(self, file_id: uuid.UUID) -> None:
        await self._session.execute(delete(AccountFile).where(AccountFile.id == file_id))
