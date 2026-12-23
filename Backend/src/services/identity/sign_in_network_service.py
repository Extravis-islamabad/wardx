"""Where people may sign in from.

Someone covered by at least one network reaches PAMX (console, API and SSH gateway) only
from the addresses of the networks covering them; someone covered by none, from anywhere.
Checked at sign-in, on every request and on every token refresh, so a change applies at
once. Nobody can save a change that would shut themselves out; ``wardx networks clear`` on
the server removes every network should it ever be needed.
"""

from __future__ import annotations

import ipaddress
import uuid
from typing import Any

from src.contracts.dto.identity.sign_in_network_dto import SignInNetworkDTO
from src.contracts.dto.identity.user_dto import UserDTO
from src.core.client_ip import in_networks, parse_networks
from src.core.context import SYSTEM_ACTOR, Actor
from src.errors.exceptions import AppError, ConflictError, NotFoundError
from src.repositories.identity.role_repository import RoleRepository
from src.repositories.identity.sign_in_network_repository import SignInNetworkRepository
from src.repositories.identity.user_repository import UserRepository
from src.services.audit.audit_service import AuditService


class InvalidNetwork(AppError):
    status_code = 422
    code = "invalid_network"


def _clean(cidrs: list[str]) -> list[str]:
    out: list[str] = []
    for value in cidrs:
        try:
            network = str(ipaddress.ip_network(value, strict=False))
        except ValueError as exc:
            raise InvalidNetwork(
                f"'{value}' is not an address or a range like 10.1.0.0/16"
            ) from exc
        if network not in out:
            out.append(network)
    return out


class SignInNetworkService:
    def __init__(
        self,
        networks: SignInNetworkRepository,
        users: UserRepository,
        roles: RoleRepository,
        audit: AuditService,
    ) -> None:
        self._networks = networks
        self._users = users
        self._roles = roles
        self._audit = audit

    async def allows(self, user: UserDTO, address: str | None) -> bool:
        cidrs = await self._networks.cidrs_for(user)
        return not cidrs or in_networks(address, parse_networks(cidrs))

    async def list(self) -> list[SignInNetworkDTO]:
        return await self._networks.list()

    async def create(self, actor: Actor, values: dict[str, Any]) -> SignInNetworkDTO:
        values = await self._checked(values)
        network = await self._networks.create({**values, "created_by": actor.id})
        await self._finish(actor, "network.create", network)
        return network

    async def update(
        self, actor: Actor, network_id: uuid.UUID, values: dict[str, Any]
    ) -> SignInNetworkDTO:
        await self._get(network_id)
        network = await self._networks.update(network_id, await self._checked(values))
        await self._finish(actor, "network.update", network)
        return network

    async def delete(self, actor: Actor, network_id: uuid.UUID) -> None:
        network = await self._get(network_id)
        await self._networks.delete(network_id)
        await self._finish(actor, "network.delete", network)

    async def clear(self) -> int:
        """Remove every network: the way back in, from the server's command line."""
        removed = await self._networks.delete_all()
        await self._audit.record(
            SYSTEM_ACTOR, "network.clear", object_type="network", details={"removed": removed}
        )
        await self._networks.commit()
        return removed

    async def _get(self, network_id: uuid.UUID) -> SignInNetworkDTO:
        network = await self._networks.get(network_id, lock=True)
        if network is None:
            raise NotFoundError("Network not found")
        return network

    async def _checked(self, values: dict[str, Any]) -> dict[str, Any]:
        roles, custom, users = (
            list(dict.fromkeys(values[k])) for k in ("roles", "custom_roles", "users")
        )
        if not (roles or custom or users):
            raise InvalidNetwork("Choose the roles or people this network is for")
        for role_id in custom:
            if await self._roles.get(role_id) is None:
                raise InvalidNetwork("One of the custom roles no longer exists")
        for user_id in users:
            if await self._users.get(user_id) is None:
                raise InvalidNetwork("One of the people no longer exists")
        return {
            **values,
            "cidrs": _clean(values["cidrs"]),
            "roles": [str(r) for r in roles],
            "custom_roles": custom,
            "users": users,
        }

    async def _finish(self, actor: Actor, action: str, network: SignInNetworkDTO) -> None:
        me = await self._users.get(actor.id)
        if not await self.allows(me, actor.source_ip):
            await self._networks.rollback()
            raise ConflictError(
                f"This would shut you out: you are at {actor.source_ip or 'an unknown address'}, "
                "which would no longer be allowed for you"
            )
        await self._audit.record(
            actor,
            action,
            object_type="network",
            object_id=network.id,
            details={
                "name": network.name,
                "cidrs": network.cidrs,
                "roles": network.roles,
                "custom_roles": [str(r) for r in network.custom_roles],
                "users": [u.username for u in network.users],
            },
        )
        await self._networks.commit()
