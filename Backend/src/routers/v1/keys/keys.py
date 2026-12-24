"""The company's encryption keys: what is in use, and starting a new version."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends

from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    FORBIDDEN_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.keys.key_responses import KeyStatusResponse, MasterKeyResponse
from src.core.enums import KeyPurpose
from src.core.permissions import KEYS_MANAGE
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.key_rotation import KeyRotationServiceDep

router = APIRouter(
    prefix="/keys", tags=["keys"], dependencies=[Depends(require_permission(KEYS_MANAGE))]
)


async def _status(service: KeyRotationServiceDep) -> list[KeyStatusResponse]:
    return [KeyStatusResponse.model_validate(k) for k in await service.status()]


@router.get(
    "",
    response_model=APIResponse[list[KeyStatusResponse]],
    summary="The company's encryption keys",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def list_keys(service: KeyRotationServiceDep) -> APIResponse[list[KeyStatusResponse]]:
    return ok(await _status(service))


@router.get(
    "/master",
    response_model=APIResponse[MasterKeyResponse],
    summary="Where the master key is, and whether it answers",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def master_key(service: KeyRotationServiceDep) -> APIResponse[MasterKeyResponse]:
    return ok(MasterKeyResponse.model_validate(await service.master()))


@router.post(
    "/{purpose}/rotate",
    response_model=APIResponse[list[KeyStatusResponse]],
    summary="Start a new version of a key",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE, **CONFLICT_RESPONSE},
)
async def rotate_key(
    purpose: Literal["vault", "files", "audit"], service: KeyRotationServiceDep, actor: ActorDep
) -> APIResponse[list[KeyStatusResponse]]:
    await service.rotate(actor, KeyPurpose(purpose))
    return ok(await _status(service), "New key version in use")
