"""Password changers router: what PAMX types on systems it has no built-in changer for.

GET    /password-changers               — every one
POST   /password-changers               — write one
PATCH  /password-changers/{changer_id}  — change it
DELETE /password-changers/{changer_id}  — remove it, once no target uses it
"""

from __future__ import annotations

import uuid
from dataclasses import asdict

from fastapi import APIRouter, Depends, status

from src.contracts.dto.rotation.changer_dto import PasswordChangerDTO
from src.contracts.schemas.requests.rotation.changer_requests import ChangerCreate, ChangerUpdate
from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    FORBIDDEN_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.rotation.changer_responses import ChangerResponse
from src.core.permissions import CHANGERS_MANAGE, INVENTORY_MANAGE
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.rotation import ChangerServiceDep

router = APIRouter(prefix="/password-changers", tags=["rotation"])


def _to_response(dto: PasswordChangerDTO) -> ChangerResponse:
    return ChangerResponse(**asdict(dto))


@router.get(
    "",
    response_model=APIResponse[list[ChangerResponse]],
    dependencies=[Depends(require_permission(INVENTORY_MANAGE))],
    summary="List password changers",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def list_changers(service: ChangerServiceDep) -> APIResponse[list[ChangerResponse]]:
    return ok([_to_response(c) for c in await service.list()])


@router.post(
    "",
    response_model=APIResponse[ChangerResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(CHANGERS_MANAGE))],
    summary="Write a password changer",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **CONFLICT_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def create_changer(
    request: ChangerCreate, service: ChangerServiceDep, actor: ActorDep
) -> APIResponse[ChangerResponse]:
    return ok(_to_response(await service.create(actor, request.model_dump())))


@router.patch(
    "/{changer_id}",
    response_model=APIResponse[ChangerResponse],
    dependencies=[Depends(require_permission(CHANGERS_MANAGE))],
    summary="Change a password changer",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def update_changer(
    changer_id: uuid.UUID, request: ChangerUpdate, service: ChangerServiceDep, actor: ActorDep
) -> APIResponse[ChangerResponse]:
    asked = request.model_dump()
    changes = {k: asked[k] for k in request.model_fields_set}
    return ok(_to_response(await service.update(actor, changer_id, changes)))


@router.delete(
    "/{changer_id}",
    response_model=APIResponse[None],
    dependencies=[Depends(require_permission(CHANGERS_MANAGE))],
    summary="Delete a password changer no target uses",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
    },
)
async def delete_changer(
    changer_id: uuid.UUID, service: ChangerServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.delete(actor, changer_id)
    return ok(None, "Password changer deleted")
