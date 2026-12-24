"""Account dependencies router: Windows services, scheduled tasks and IIS application pools
that run as an account and get its new password after every change.

GET    /accounts/{account_id}/dependencies               — the registered ones and their state
POST   /accounts/{account_id}/dependencies/find          — look on a computer for more
POST   /accounts/{account_id}/dependencies               — register some
PATCH  /accounts/{account_id}/dependencies/{id}          — restart the service or not
POST   /accounts/{account_id}/dependencies/{id}/update   — give it the current password again
DELETE /accounts/{account_id}/dependencies/{id}          — stop updating it
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from src.contracts.dto.rotation.dependency_dto import DependencyDTO
from src.contracts.schemas.requests.rotation.dependency_requests import (
    DependenciesAdd,
    DependenciesFind,
    DependencyUpdate,
)
from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    FORBIDDEN_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.rotation.dependency_responses import (
    DependencyResponse,
    FoundUsesResponse,
    UseResponse,
)
from src.core.permissions import INVENTORY_MANAGE, INVENTORY_VIEW
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.rotation import DependencyServiceDep

router = APIRouter(prefix="/accounts/{account_id}/dependencies", tags=["rotation"])
_MANAGE = [Depends(require_permission(INVENTORY_MANAGE))]
_READ = {**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE, **NOT_FOUND_RESPONSE}
_WRITE = {**_READ, **CONFLICT_RESPONSE, **VALIDATION_ERROR_RESPONSE}


def _all(found: list[DependencyDTO]) -> APIResponse[list[DependencyResponse]]:
    fields = DependencyResponse.model_fields
    return ok([DependencyResponse(**{f: getattr(d, f) for f in fields}) for d in found])


@router.get(
    "",
    response_model=APIResponse[list[DependencyResponse]],
    dependencies=[Depends(require_permission(INVENTORY_VIEW))],
    summary="What runs as the account and gets its new password",
    responses=_READ,
)
async def list_dependencies(
    account_id: uuid.UUID, service: DependencyServiceDep, actor: ActorDep
) -> APIResponse[list[DependencyResponse]]:
    return _all(await service.list(actor, account_id))


@router.post(
    "/find",
    response_model=APIResponse[FoundUsesResponse],
    dependencies=_MANAGE,
    summary="Look on a Windows computer for what runs as the account",
    responses=_WRITE,
)
async def find_dependencies(
    account_id: uuid.UUID, request: DependenciesFind, service: DependencyServiceDep, actor: ActorDep
) -> APIResponse[FoundUsesResponse]:
    found = await service.find(actor, account_id, request.target_id, request.via_account_id)
    return ok(
        FoundUsesResponse(
            found=[UseResponse(kind=kind, name=name) for kind, name in found.found],
            unread=list(found.unread),
        )
    )


@router.post(
    "",
    response_model=APIResponse[list[DependencyResponse]],
    status_code=status.HTTP_201_CREATED,
    dependencies=_MANAGE,
    summary="Register dependencies",
    responses=_WRITE,
)
async def add_dependencies(
    account_id: uuid.UUID, request: DependenciesAdd, service: DependencyServiceDep, actor: ActorDep
) -> APIResponse[list[DependencyResponse]]:
    return _all(
        await service.add(
            actor,
            account_id,
            request.target_id,
            request.via_account_id,
            [(u.kind, u.name) for u in request.uses],
            restart=request.restart,
        )
    )


@router.patch(
    "/{dependency_id}",
    response_model=APIResponse[list[DependencyResponse]],
    dependencies=_MANAGE,
    summary="Whether a service is restarted after a change",
    responses=_WRITE,
)
async def change_dependency(
    account_id: uuid.UUID,
    dependency_id: uuid.UUID,
    request: DependencyUpdate,
    service: DependencyServiceDep,
    actor: ActorDep,
) -> APIResponse[list[DependencyResponse]]:
    return _all(await service.set_restart(actor, account_id, dependency_id, request.restart))


@router.post(
    "/{dependency_id}/update",
    response_model=APIResponse[list[DependencyResponse]],
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=_MANAGE,
    summary="Give a dependency the current password again",
    responses=_WRITE,
)
async def update_dependency(
    account_id: uuid.UUID, dependency_id: uuid.UUID, service: DependencyServiceDep, actor: ActorDep
) -> APIResponse[list[DependencyResponse]]:
    return _all(await service.update_now(actor, account_id, dependency_id))


@router.delete(
    "/{dependency_id}",
    response_model=APIResponse[None],
    dependencies=_MANAGE,
    summary="Stop updating a dependency",
    responses=_READ,
)
async def remove_dependency(
    account_id: uuid.UUID, dependency_id: uuid.UUID, service: DependencyServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.remove(actor, account_id, dependency_id)
    return ok(None, "Dependency removed")
