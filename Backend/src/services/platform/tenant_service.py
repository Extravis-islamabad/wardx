"""The companies of this installation: add, rename, suspend and resume.

Adding one creates its database, brings it up to date and creates its first administrator,
who then runs that company alone: the default company's administrators manage the list, and
see nothing inside another company.

A company is ``provisioning`` until all of that worked. If it stops half way, adding the same
code again picks up where it left off. Suspending keeps everything and refuses every sign-in,
token and gateway session. There is no delete here: destroying a company's keys and data
needs a procedure of its own (Backend/TENANCY_KEYS.md §7).
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from src.contracts.dto.platform.tenant_dto import ACTIVE, PROVISIONING, SUSPENDED, TenantDTO
from src.core.context import Actor
from src.core.tenant import DEFAULT_TENANT_ID, TenantContext
from src.errors.exceptions import ConflictError, NotFoundError
from src.repositories.platform.tenant_repository import TenantRepository
from src.services.audit.audit_service import AuditService
from src.services.platform.tenant_registry import TenantRegistry

# Creates the database, migrates it and creates the first administrator; safe to repeat.
Provision = Callable[[TenantContext, str, str], Awaitable[None]]


def database_name(code: str) -> str:
    return "pamx_" + code.replace("-", "_")


def _view(tenant: TenantDTO) -> dict[str, Any]:
    return {"code": tenant.code, "name": tenant.name, "state": tenant.state}


class TenantService:
    def __init__(
        self,
        tenants: TenantRepository,
        audit: AuditService,
        registry: TenantRegistry,
        provision: Provision,
    ) -> None:
        self._tenants = tenants
        self._audit = audit
        self._registry = registry
        self._provision = provision

    async def list(self) -> list[TenantDTO]:
        return await self._tenants.list()

    async def create(
        self, actor: Actor, *, code: str, name: str, admin_username: str, admin_password: str
    ) -> TenantDTO:
        tenant = await self._tenants.by_code(code)
        if tenant is not None and tenant.state != PROVISIONING:
            raise ConflictError(f"There is already a company with the code '{code}'")
        if tenant is None:
            database = database_name(code)
            if any(t.database_name == database for t in await self._tenants.list()):
                raise ConflictError(f"The code '{code}' is too close to another company's")
            tenant = await self._tenants.add(
                {
                    "id": uuid.uuid4(),
                    "code": code,
                    "name": name,
                    "database_name": database,
                    "state": PROVISIONING,
                    "created_by": actor.id,
                }
            )
            await self._audit.record(
                actor,
                "tenant.create",
                object_type="tenant",
                object_id=tenant.id,
                details={**_view(tenant), "admin_username": admin_username},
            )
            await self._tenants.commit()

        await self._tenants.lock_provisioning()
        if (await self._tenants.get(tenant.id, lock=True)).state != PROVISIONING:
            raise ConflictError(f"There is already a company with the code '{code}'")
        await self._provision(tenant.context(), admin_username, admin_password)
        before = tenant
        tenant = await self._tenants.update(tenant.id, {"state": ACTIVE, "name": name})
        await self._record_change(actor, before, tenant)
        return tenant

    async def update(
        self,
        actor: Actor,
        tenant_id: uuid.UUID,
        *,
        name: str | None = None,
        suspended: bool | None = None,
    ) -> TenantDTO:
        before = await self._tenants.get(tenant_id, lock=True)
        if before is None:
            raise NotFoundError("Company not found")
        changes: dict[str, Any] = {}
        if name is not None:
            changes["name"] = name
        if suspended is not None:
            if tenant_id == DEFAULT_TENANT_ID:
                raise ConflictError("The main company runs PAMX and cannot be suspended")
            if before.state == PROVISIONING:
                raise ConflictError("This company was never finished; add it again to finish it")
            changes["state"] = SUSPENDED if suspended else ACTIVE
        after = await self._tenants.update(tenant_id, changes)
        if _view(after) != _view(before):
            await self._record_change(actor, before, after)
        return after

    async def _record_change(self, actor: Actor, before: TenantDTO, after: TenantDTO) -> None:
        await self._audit.record(
            actor,
            "tenant.update",
            object_type="tenant",
            object_id=after.id,
            details={"before": _view(before), "after": _view(after)},
        )
        await self._tenants.commit()
        self._registry.invalidate()
