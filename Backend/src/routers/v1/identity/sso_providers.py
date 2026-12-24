"""Identity providers router.

GET    /sso-providers                     — every provider
POST   /sso-providers                     — add one
PUT    /sso-providers/{provider_id}       — change it
DELETE /sso-providers/{provider_id}       — remove it; its people can no longer sign in
POST   /sso-providers/{provider_id}/test  — whether it answers
POST   /sso-providers/metadata            — read a SAML provider's metadata file
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from src.contracts.schemas.requests.identity.sso_requests import SsoMetadata, SsoProviderSave
from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    FORBIDDEN_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.identity.sso_responses import (
    SsoMetadataResponse,
    SsoProviderResponse,
    SsoTestResponse,
)
from src.core.permissions import DIRECTORY_MANAGE
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.sso import SsoProviderServiceDep
from src.services.identity.sso_provider_service import read_metadata

_MANAGE = [Depends(require_permission(DIRECTORY_MANAGE))]
_SAVE = {**CONFLICT_RESPONSE, **VALIDATION_ERROR_RESPONSE, **NOT_FOUND_RESPONSE}

router = APIRouter(
    prefix="/sso-providers",
    tags=["single sign-on"],
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)


@router.get(
    "",
    response_model=APIResponse[list[SsoProviderResponse]],
    dependencies=_MANAGE,
    summary="List identity providers",
)
async def list_sso_providers(
    service: SsoProviderServiceDep,
) -> APIResponse[list[SsoProviderResponse]]:
    return ok([SsoProviderResponse.model_validate(p) for p in await service.providers()])


@router.post(
    "/metadata",
    response_model=APIResponse[SsoMetadataResponse],
    dependencies=_MANAGE,
    summary="Read a SAML provider's metadata",
    responses=VALIDATION_ERROR_RESPONSE,
)
async def read_sso_metadata(request: SsoMetadata) -> APIResponse[SsoMetadataResponse]:
    return ok(SsoMetadataResponse(**read_metadata(request.xml)))


@router.post(
    "",
    response_model=APIResponse[SsoProviderResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=_MANAGE,
    summary="Add an identity provider",
    responses=_SAVE,
)
async def create_sso_provider(
    request: SsoProviderSave, service: SsoProviderServiceDep, actor: ActorDep
) -> APIResponse[SsoProviderResponse]:
    provider = await service.save(actor, None, request.model_dump(mode="json"))
    return ok(SsoProviderResponse.model_validate(provider))


@router.put(
    "/{provider_id}",
    response_model=APIResponse[SsoProviderResponse],
    dependencies=_MANAGE,
    summary="Change an identity provider",
    responses=_SAVE,
)
async def update_sso_provider(
    provider_id: uuid.UUID,
    request: SsoProviderSave,
    service: SsoProviderServiceDep,
    actor: ActorDep,
) -> APIResponse[SsoProviderResponse]:
    provider = await service.save(actor, provider_id, request.model_dump(mode="json"))
    return ok(SsoProviderResponse.model_validate(provider))


@router.delete(
    "/{provider_id}",
    response_model=APIResponse[None],
    dependencies=_MANAGE,
    summary="Remove an identity provider",
    responses=NOT_FOUND_RESPONSE,
)
async def delete_sso_provider(
    provider_id: uuid.UUID, service: SsoProviderServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.delete(actor, provider_id)
    return ok(None, "Provider removed")


@router.post(
    "/{provider_id}/test",
    response_model=APIResponse[SsoTestResponse],
    dependencies=_MANAGE,
    summary="Whether the provider answers",
    responses={**NOT_FOUND_RESPONSE, **VALIDATION_ERROR_RESPONSE},
)
async def test_sso_provider(
    provider_id: uuid.UUID, service: SsoProviderServiceDep
) -> APIResponse[SsoTestResponse]:
    return ok(SsoTestResponse(message=await service.test(provider_id)))
