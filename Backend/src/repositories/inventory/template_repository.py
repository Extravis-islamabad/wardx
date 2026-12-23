"""Secret templates (inventory.secret_templates)."""

from __future__ import annotations

import builtins
import uuid
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from src.contracts.dto.inventory.template_dto import SecretTemplateDTO, TemplateFieldDTO
from src.errors.exceptions import ConflictError
from src.models import Account, SecretTemplate
from src.repositories.base import BaseRepository


def template_dto(row: SecretTemplate, account_count: int = 0) -> SecretTemplateDTO:
    return SecretTemplateDTO(
        id=row.id,
        name=row.name,
        description=row.description,
        secret_type=row.secret_type,
        fields=tuple(TemplateFieldDTO.load(f) for f in row.fields),
        account_count=account_count,
    )


class TemplateRepository(BaseRepository):
    async def list(self) -> builtins.list[SecretTemplateDTO]:
        used = (
            select(Account.template_id, func.count().label("n"))
            .where(Account.template_id.is_not(None))
            .group_by(Account.template_id)
            .subquery()
        )
        rows = await self._session.execute(
            select(SecretTemplate, func.coalesce(used.c.n, 0))
            .outerjoin(used, used.c.template_id == SecretTemplate.id)
            .order_by(func.lower(SecretTemplate.name))
        )
        return [template_dto(row, n) for row, n in rows.all()]

    async def get(
        self, template_id: uuid.UUID, *, lock: bool = False, share: bool = False
    ) -> SecretTemplateDTO | None:
        """``share`` keeps the template from changing while an account is filled in from it;
        ``lock`` is for changing it."""
        stmt = (
            select(SecretTemplate)
            .where(SecretTemplate.id == template_id)
            .execution_options(populate_existing=True)
        )
        if lock or share:
            stmt = stmt.with_for_update(read=share)
        row = await self._session.scalar(stmt)
        if row is None:
            return None
        count = await self._session.scalar(
            select(func.count()).select_from(Account).where(Account.template_id == template_id)
        )
        return template_dto(row, count or 0)

    async def accounts_with_field(self, template_id: uuid.UUID, key: str) -> int:
        """How many of the template's accounts hold a value in this field."""
        count = await self._session.scalar(
            select(func.count())
            .select_from(Account)
            .where(
                Account.template_id == template_id,
                or_(Account.field_values.has_key(key), Account.secret_fields.any(key)),
            )
        )
        return count or 0

    async def create(self, values: dict[str, Any]) -> SecretTemplateDTO:
        row = SecretTemplate(**values)
        self._session.add(row)
        await self._flush()
        return template_dto(row)

    async def update(self, template_id: uuid.UUID, changes: dict[str, Any]) -> None:
        row = await self._session.get(SecretTemplate, template_id)
        for field, value in changes.items():
            setattr(row, field, value)
        await self._flush()

    async def delete(self, template_id: uuid.UUID) -> None:
        await self._session.delete(await self._session.get(SecretTemplate, template_id))
        try:
            await self._session.flush()
        except IntegrityError as exc:  # an account was given it meanwhile
            raise ConflictError("Accounts still use this template") from exc

    async def _flush(self) -> None:
        try:
            await self._session.flush()
        except IntegrityError as exc:
            raise ConflictError("A template with this name already exists") from exc
