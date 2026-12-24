"""Custom roles: what each one allows. Only administrators change them (``roles.manage``).

A change applies to everyone holding the role on their next request: permissions are read
from the database each time, never from the token.
"""

from __future__ import annotations

import uuid
from typing import Any

from src.contracts.dto.identity.role_dto import CustomRoleDTO
from src.core.context import Actor
from src.core.enums import Role
from src.core.permission_catalog import GRANTABLE, with_requirements
from src.errors.exceptions import AppError, ConflictError, NotFoundError
from src.repositories.identity.role_repository import RoleRepository
from src.services.audit.audit_service import AuditService


class InvalidRole(AppError):
    status_code = 422
    code = "invalid_role"


def _check_name(name: str) -> None:
    if name.lower() in {r.value for r in Role} | {"administrator"}:
        raise ConflictError("That is the name of a built-in role")


def _check_permissions(codenames: list[str]) -> list[str]:
    asked = frozenset(codenames)
    if unknown := asked - GRANTABLE:
        raise InvalidRole(f"A custom role cannot hold: {', '.join(sorted(unknown))}")
    return sorted(with_requirements(asked))


class RoleService:
    def __init__(self, roles: RoleRepository, audit: AuditService) -> None:
        self._roles = roles
        self._audit = audit

    async def list(self) -> tuple[list[CustomRoleDTO], dict[str, int]]:
        """The custom roles, and how many people hold each built-in one."""
        return await self._roles.list(), await self._roles.built_in_counts()

    async def _get(self, role_id: uuid.UUID, *, lock: bool = False) -> CustomRoleDTO:
        role = await self._roles.get(role_id, lock=lock)
        if role is None:
            raise NotFoundError("Role not found")
        return role

    async def create(self, actor: Actor, values: dict[str, Any]) -> CustomRoleDTO:
        _check_name(values["name"])
        permissions = _check_permissions(values["permissions"])
        role = await self._roles.create(
            {**values, "permissions": permissions, "created_by": actor.id}
        )
        await self._audit.record(
            actor,
            "role.create",
            object_type="role",
            object_id=role.id,
            details={
                "name": role.name,
                "permissions": permissions,
                "requires_mfa": role.requires_mfa,
            },
        )
        await self._roles.commit()
        return role

    async def update(
        self, actor: Actor, role_id: uuid.UUID, changes: dict[str, Any]
    ) -> CustomRoleDTO:
        before = await self._get(role_id, lock=True)
        if "name" in changes:
            _check_name(changes["name"])
        details: dict[str, Any] = {"name": changes.get("name", before.name)}
        if "permissions" in changes:
            changes = {**changes, "permissions": _check_permissions(changes["permissions"])}
            after = frozenset(changes["permissions"])
            details["added"] = sorted(after - before.permissions)
            details["removed"] = sorted(before.permissions - after)
        if "requires_mfa" in changes:
            details["requires_mfa"] = changes["requires_mfa"]
        details["people"] = before.user_count
        await self._roles.update(role_id, changes)
        await self._audit.record(
            actor, "role.update", object_type="role", object_id=role_id, details=details
        )
        await self._roles.commit()
        return await self._get(role_id)

    async def delete(self, actor: Actor, role_id: uuid.UUID) -> None:
        role = await self._get(role_id, lock=True)
        if role.user_count:
            raise ConflictError(f"{role.user_count} people hold this role; give them another first")
        if await self._roles.mapped_in_directory(role_id):
            raise ConflictError("A directory group gives this role; change the mapping first")
        await self._roles.delete(role_id)
        await self._audit.record(
            actor,
            "role.delete",
            object_type="role",
            object_id=role_id,
            details={"name": role.name, "permissions": sorted(role.permissions)},
        )
        await self._roles.commit()
