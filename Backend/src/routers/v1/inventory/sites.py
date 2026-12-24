"""Sites router: networks PAMX reaches through an engine there.

GET    /sites                                  — all, with their engines and whether they are up
POST   /sites                                  — add one
PUT    /sites/{site_id}                        — rename, describe, switch off
DELETE /sites/{site_id}                        — refused while a target or source uses it
POST   /sites/{site_id}/engines                — register an engine's public key
DELETE /sites/{site_id}/engines/{engine_id}    — turn it away from now on
GET    /sites/{site_id}/engines/{engine_id}/setup — what its machine needs to dial in
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from src.contracts.schemas.requests.inventory.site_requests import EngineAdd, SiteSave
from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    FORBIDDEN_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.inventory.site_responses import (
    EngineSetupResponse,
    SiteResponse,
)
from src.core.permissions import INVENTORY_MANAGE, INVENTORY_VIEW
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.sites import SiteServiceDep

router = APIRouter(prefix="/sites", tags=["inventory"])
_MANAGE = [Depends(require_permission(INVENTORY_MANAGE))]
_READ = {**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE}
_ONE = {**_READ, **NOT_FOUND_RESPONSE}
_WRITE = {**_ONE, **CONFLICT_RESPONSE, **VALIDATION_ERROR_RESPONSE}


@router.get(
    "",
    response_model=APIResponse[list[SiteResponse]],
    dependencies=[Depends(require_permission(INVENTORY_VIEW))],
    summary="List sites and their engines",
    responses=_READ,
)
async def list_sites(service: SiteServiceDep) -> APIResponse[list[SiteResponse]]:
    return ok([SiteResponse.model_validate(s) for s in await service.list()])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=APIResponse[SiteResponse],
    dependencies=_MANAGE,
    summary="Add a site",
    responses=_WRITE,
)
async def create_site(
    body: SiteSave, service: SiteServiceDep, actor: ActorDep
) -> APIResponse[SiteResponse]:
    return ok(SiteResponse.model_validate(await service.save(actor, None, body.model_dump())))


@router.put(
    "/{site_id}",
    response_model=APIResponse[SiteResponse],
    dependencies=_MANAGE,
    summary="Change a site",
    responses=_WRITE,
)
async def update_site(
    site_id: uuid.UUID, body: SiteSave, service: SiteServiceDep, actor: ActorDep
) -> APIResponse[SiteResponse]:
    return ok(SiteResponse.model_validate(await service.save(actor, site_id, body.model_dump())))


@router.delete(
    "/{site_id}",
    response_model=APIResponse[None],
    dependencies=_MANAGE,
    summary="Delete a site nothing uses",
    responses={**_ONE, **CONFLICT_RESPONSE},
)
async def delete_site(
    site_id: uuid.UUID, service: SiteServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.delete(actor, site_id)
    return ok(None)


@router.post(
    "/{site_id}/engines",
    status_code=status.HTTP_201_CREATED,
    response_model=APIResponse[SiteResponse],
    dependencies=_MANAGE,
    summary="Register an engine",
    responses=_WRITE,
)
async def add_engine(
    site_id: uuid.UUID, body: EngineAdd, service: SiteServiceDep, actor: ActorDep
) -> APIResponse[SiteResponse]:
    site = await service.add_engine(actor, site_id, body.name, body.public_key)
    return ok(SiteResponse.model_validate(site))


@router.delete(
    "/{site_id}/engines/{engine_id}",
    response_model=APIResponse[SiteResponse],
    dependencies=_MANAGE,
    summary="Remove an engine",
    responses=_ONE,
)
async def remove_engine(
    site_id: uuid.UUID, engine_id: uuid.UUID, service: SiteServiceDep, actor: ActorDep
) -> APIResponse[SiteResponse]:
    return ok(SiteResponse.model_validate(await service.remove_engine(actor, site_id, engine_id)))


@router.get(
    "/{site_id}/engines/{engine_id}/setup",
    response_model=APIResponse[EngineSetupResponse],
    dependencies=_MANAGE,
    summary="What the engine's machine needs to dial in",
    responses=_ONE,
)
async def engine_setup(
    site_id: uuid.UUID, engine_id: uuid.UUID, service: SiteServiceDep
) -> APIResponse[EngineSetupResponse]:
    return ok(EngineSetupResponse.model_validate(await service.setup(site_id, engine_id)))
