"""Companies router (the installation's tenants).

GET   /auth/options          — what the sign-in form must ask for (public)
GET   /tenants               — every company
POST  /tenants               — add a company: its database and its first administrator
PATCH /tenants/{tenant_id}   — rename, suspend or resume it
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from src.contracts.dto.platform.tenant_dto import TenantDTO
from src.contracts.schemas.requests.platform.tenant_requests import TenantCreate, TenantUpdate
from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    FORBIDDEN_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.platform.tenant_responses import (
    SignInOptionsResponse,
    TenantResponse,
)
from src.core.permissions import TENANTS_MANAGE
from src.core.tenant import DEFAULT_TENANT_ID
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.platform import TenantServiceDep
from src.services.platform.tenant_registry import registry

router = APIRouter(tags=["companies"])


def _response(t: TenantDTO) -> TenantResponse:
    return TenantResponse(
        id=t.id,
        code=t.code,
        name=t.name,
        state=t.state,
        is_default=t.id == DEFAULT_TENANT_ID,
        created_at=t.created_at,
    )


@router.get(
    "/auth/options",
    response_model=APIResponse[SignInOptionsResponse],
    summary="What the sign-in form asks for",
)
async def sign_in_options() -> APIResponse[SignInOptionsResponse]:
    return ok(SignInOptionsResponse(ask_company=await registry.has_several()))


@router.get(
    "/tenants",
    response_model=APIResponse[list[TenantResponse]],
    dependencies=[Depends(require_permission(TENANTS_MANAGE))],
    summary="List companies",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def list_tenants(service: TenantServiceDep) -> APIResponse[list[TenantResponse]]:
    return ok([_response(t) for t in await service.list()])


@router.post(
    "/tenants",
    response_model=APIResponse[TenantResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(TENANTS_MANAGE))],
    summary="Add a company with its own database and first administrator",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **CONFLICT_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def create_tenant(
    request: TenantCreate, service: TenantServiceDep, actor: ActorDep
) -> APIResponse[TenantResponse]:
    return ok(_response(await service.create(actor, **request.model_dump())), "Company added")


@router.patch(
    "/tenants/{tenant_id}",
    response_model=APIResponse[TenantResponse],
    dependencies=[Depends(require_permission(TENANTS_MANAGE))],
    summary="Rename, suspend or resume a company",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def update_tenant(
    tenant_id: uuid.UUID, request: TenantUpdate, service: TenantServiceDep, actor: ActorDep
) -> APIResponse[TenantResponse]:
    return ok(
        _response(await service.update(actor, tenant_id, **request.model_dump(exclude_unset=True)))
    )
