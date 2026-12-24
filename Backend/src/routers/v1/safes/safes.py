"""Safes router.

GET   /safes              — safes the caller can list (every safe with safes.manage)
GET   /safes/health       — each active safe's health and break-glass coverage (safes.manage)
GET   /safes/stats        — KPI counts over the safes the caller can list
GET   /safes/tree         — the folder tree the caller can list, as a flat list
GET   /safes/{safe_id}    — one safe
POST  /safes              — create a safe (safes.manage)
PATCH /safes/{safe_id}    — rename, describe, activate or deactivate (safes.manage)
PUT   /safes/{safe_id}/location — move a folder, or change inheritance (safes.manage)
"""

from __future__ import annotations

import uuid
from dataclasses import asdict, replace
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from src.contracts.dto.safes.safe_dto import SafeDTO
from src.contracts.schemas.requests.common import PageParams
from src.contracts.schemas.requests.safes.safe_requests import (
    FolderMove,
    SafeCreate,
    SafeUpdate,
)
from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    FORBIDDEN_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    PaginatedAPIResponse,
    ok,
)
from src.contracts.schemas.responses.dashboard.stats_responses import SafeStatsResponse
from src.contracts.schemas.responses.safes.safe_responses import (
    FolderResponse,
    SafeHealthReportResponse,
    SafeResponse,
)
from src.core.permissions import INVENTORY_VIEW, SAFES_MANAGE
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.safes import FolderServiceDep, SafeHealthServiceDep, SafeServiceDep
from src.routers.v1.safes.health_mappers import coverage_response, health_response

router = APIRouter(prefix="/safes", tags=["safes"])


def _to_response(
    dto: SafeDTO, perms: frozenset[str] = frozenset(), health: str | None = None
) -> SafeResponse:
    return SafeResponse(
        id=dto.id,
        name=dto.name,
        description=dto.description,
        is_active=dto.is_active,
        account_count=dto.account_count,
        member_count=dto.member_count,
        my_permissions=sorted(perms),
        health=health,
        allow_app_fetch=dto.allow_app_fetch,
        app_cache_seconds=dto.app_cache_seconds,
        parent_id=dto.parent_id,
        inherit_permissions=dto.inherit_permissions,
        inherit_policy=dto.inherit_policy,
        permission_source_id=dto.permission_source_id,
        personal=dto.is_personal,
        created_at=dto.created_at,
        updated_at=dto.updated_at,
    )


@router.get(
    "",
    response_model=PaginatedAPIResponse[SafeResponse],
    dependencies=[Depends(require_permission(INVENTORY_VIEW))],
    summary="List safes",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def list_safes(
    service: SafeServiceDep,
    health: SafeHealthServiceDep,
    actor: ActorDep,
    paging: Annotated[PageParams, Depends()],
    search: Annotated[str | None, Query(max_length=100)] = None,
) -> PaginatedAPIResponse[SafeResponse]:
    rows, total = await service.list(
        actor, search=search, page=paging.page, page_size=paging.page_size
    )
    perms = await service.my_permissions(actor)
    states = {h.safe_id: h.state for h in await health.safes()} if actor.can(SAFES_MANAGE) else {}
    return PaginatedAPIResponse[SafeResponse](
        data=[_to_response(s, perms.get(s.id, frozenset()), states.get(s.id)) for s in rows],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.get(
    "/health",
    response_model=APIResponse[SafeHealthReportResponse],
    dependencies=[Depends(require_permission(SAFES_MANAGE))],
    summary="Health of every active safe, and break-glass coverage",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def safe_health(service: SafeHealthServiceDep) -> APIResponse[SafeHealthReportResponse]:
    coverage = await service.break_glass()
    return ok(
        SafeHealthReportResponse(
            break_glass=coverage_response(coverage),
            safes=[health_response(s) for s in await service.safes(coverage)],
        )
    )


@router.get(
    "/stats",
    response_model=APIResponse[SafeStatsResponse],
    dependencies=[Depends(require_permission(INVENTORY_VIEW))],
    summary="KPI counts over the safes you can list",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def safe_stats(
    service: SafeServiceDep, health: SafeHealthServiceDep, actor: ActorDep
) -> APIResponse[SafeStatsResponse]:
    stats = await service.stats(actor)
    if actor.can(SAFES_MANAGE):
        # Health is for safes.manage, which also lists every safe: the same rows.
        states = [h.state for h in await health.safes()]
        stats = replace(
            stats,
            break_glass_only=states.count("break_glass_only"),
            unreachable=states.count("unreachable"),
        )
    return ok(SafeStatsResponse(**asdict(stats)))


@router.get(
    "/tree",
    response_model=APIResponse[list[FolderResponse]],
    dependencies=[Depends(require_permission(INVENTORY_VIEW))],
    summary="The folder tree you can list",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def folder_tree(
    service: FolderServiceDep, safes: SafeServiceDep, actor: ActorDep
) -> APIResponse[list[FolderResponse]]:
    perms = await safes.my_permissions(actor)
    return ok(
        [
            FolderResponse(
                id=f.id,
                name=f.name,
                parent_id=f.parent_id,
                inherit_permissions=f.inherit_permissions,
                inherit_policy=f.inherit_policy,
                is_active=f.is_active,
                account_count=f.account_count,
                my_permissions=sorted(perms.get(f.id, frozenset())),
                personal=f.is_personal,
            )
            for f in await service.tree(actor)
        ]
    )


@router.get(
    "/{safe_id}",
    response_model=APIResponse[SafeResponse],
    dependencies=[Depends(require_permission(INVENTORY_VIEW))],
    summary="Get a safe",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE, **NOT_FOUND_RESPONSE},
)
async def get_safe(
    safe_id: uuid.UUID, service: SafeServiceDep, actor: ActorDep
) -> APIResponse[SafeResponse]:
    safe = await service.get(actor, safe_id)
    perms = await service.my_permissions(actor)
    return ok(_to_response(safe, perms.get(safe.id, frozenset())))


@router.post(
    "",
    response_model=APIResponse[SafeResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(SAFES_MANAGE))],
    summary="Create a safe",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **CONFLICT_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def create_safe(
    request: SafeCreate, service: SafeServiceDep, actor: ActorDep
) -> APIResponse[SafeResponse]:
    return ok(_to_response(await service.create(actor, request.model_dump())))


@router.patch(
    "/{safe_id}",
    response_model=APIResponse[SafeResponse],
    dependencies=[Depends(require_permission(SAFES_MANAGE))],
    summary="Update a safe",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def update_safe(
    safe_id: uuid.UUID, request: SafeUpdate, service: SafeServiceDep, actor: ActorDep
) -> APIResponse[SafeResponse]:
    changes = {k: v for k, v in request.model_dump(exclude_unset=True).items() if v is not None}
    safe = await service.update(actor, safe_id, changes)
    perms = await service.my_permissions(actor)
    return ok(_to_response(safe, perms.get(safe.id, frozenset())))


@router.put(
    "/{safe_id}/location",
    response_model=APIResponse[SafeResponse],
    dependencies=[Depends(require_permission(SAFES_MANAGE))],
    summary="Move a folder, or change what it inherits from its parent",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def move_folder(
    safe_id: uuid.UUID,
    request: FolderMove,
    folders: FolderServiceDep,
    service: SafeServiceDep,
    actor: ActorDep,
) -> APIResponse[SafeResponse]:
    await folders.move(actor, safe_id, **request.model_dump())
    perms = await service.my_permissions(actor)
    return ok(_to_response(await service.get(actor, safe_id), perms.get(safe_id, frozenset())))
