"""Sign-in networks (iam.sign_in_networks)."""

from __future__ import annotations

import builtins
import uuid
from typing import Any

from sqlalchemy import any_, delete, func, literal, or_, select
from sqlalchemy.exc import IntegrityError

from src.contracts.dto.identity.sign_in_network_dto import CoveredUserDTO, SignInNetworkDTO
from src.contracts.dto.identity.user_dto import UserDTO
from src.errors.exceptions import ConflictError
from src.models import SignInNetwork, User
from src.repositories.base import BaseRepository


class SignInNetworkRepository(BaseRepository):
    async def _to_dtos(self, rows: builtins.list[SignInNetwork]) -> builtins.list[SignInNetworkDTO]:
        ids = {user_id for row in rows for user_id in row.users}
        found = await self._session.execute(select(User.id, User.username).where(User.id.in_(ids)))
        names = dict(found.tuples().all())
        return [
            SignInNetworkDTO(
                id=row.id,
                name=row.name,
                description=row.description,
                cidrs=list(row.cidrs),
                roles=list(row.roles),
                custom_roles=list(row.custom_roles),
                users=[CoveredUserDTO(u, names[u]) for u in row.users if u in names],
                updated_at=row.updated_at,
            )
            for row in rows
        ]

    async def list(self) -> builtins.list[SignInNetworkDTO]:
        rows = await self._session.scalars(
            select(SignInNetwork).order_by(func.lower(SignInNetwork.name))
        )
        return await self._to_dtos(list(rows))

    async def get(self, network_id: uuid.UUID, *, lock: bool = False) -> SignInNetworkDTO | None:
        row = await self._session.get(SignInNetwork, network_id, with_for_update=lock or None)
        return (await self._to_dtos([row]))[0] if row else None

    async def cidrs_for(self, user: UserDTO) -> builtins.list[str]:
        """Every range of every network covering this person; empty when none does."""
        covered = [literal(user.id) == any_(SignInNetwork.users)]
        if user.custom_role_id is not None:
            covered.append(literal(user.custom_role_id) == any_(SignInNetwork.custom_roles))
        else:
            covered.append(literal(str(user.role)) == any_(SignInNetwork.roles))
        rows = await self._session.scalars(select(SignInNetwork.cidrs).where(or_(*covered)))
        return [cidr for cidrs in rows for cidr in cidrs]

    async def create(self, values: dict[str, Any]) -> SignInNetworkDTO:
        row = SignInNetwork(**values)
        self._session.add(row)
        await self._flush()
        return (await self._to_dtos([row]))[0]

    async def update(self, network_id: uuid.UUID, values: dict[str, Any]) -> SignInNetworkDTO:
        row = await self._session.get(SignInNetwork, network_id)
        for field, value in values.items():
            setattr(row, field, value)
        await self._flush()
        return (await self._to_dtos([row]))[0]

    async def delete(self, network_id: uuid.UUID) -> None:
        await self._session.execute(delete(SignInNetwork).where(SignInNetwork.id == network_id))

    async def delete_all(self) -> int:
        return (await self._session.execute(delete(SignInNetwork))).rowcount

    async def _flush(self) -> None:
        try:
            await self._session.flush()
        except IntegrityError as exc:
            raise ConflictError("A network with this name already exists") from exc
