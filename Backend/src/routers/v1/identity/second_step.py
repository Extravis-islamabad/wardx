"""The company's own system for the second step of signing in: RADIUS or Duo.

GET    /second-step        — how it is set up; null when it is not
PUT    /second-step        — set it up or change it
DELETE /second-step        — remove it; people's own apps and keys stay
POST   /second-step/test   — ask it about yourself
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from src.contracts.schemas.requests.identity.second_step_requests import (
    SecondStepSave,
    SecondStepTest,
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
from src.contracts.schemas.responses.identity.second_step_responses import (
    SecondStepResponse,
    SecondStepTestResponse,
)
from src.core.permissions import DIRECTORY_MANAGE
from src.dependencies.auth import ActorDep, client_ip, require_permission
from src.dependencies.identity import SecondStepServiceDep

_MANAGE = [Depends(require_permission(DIRECTORY_MANAGE))]

router = APIRouter(
    prefix="/second-step",
    tags=["second step"],
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)


@router.get(
    "",
    response_model=APIResponse[SecondStepResponse | None],
    dependencies=_MANAGE,
    summary="The system for the second step",
)
async def get_second_step(
    service: SecondStepServiceDep,
) -> APIResponse[SecondStepResponse | None]:
    found = await service.get()
    return ok(SecondStepResponse.model_validate(found) if found else None)


@router.put(
    "",
    response_model=APIResponse[SecondStepResponse],
    dependencies=_MANAGE,
    summary="Set up the system for the second step",
    responses={**CONFLICT_RESPONSE, **VALIDATION_ERROR_RESPONSE},
)
async def save_second_step(
    request: SecondStepSave, service: SecondStepServiceDep, actor: ActorDep
) -> APIResponse[SecondStepResponse]:
    return ok(SecondStepResponse.model_validate(await service.save(actor, request.model_dump())))


@router.delete(
    "",
    response_model=APIResponse[None],
    dependencies=_MANAGE,
    summary="Remove the system for the second step",
    responses=NOT_FOUND_RESPONSE,
)
async def delete_second_step(service: SecondStepServiceDep, actor: ActorDep) -> APIResponse[None]:
    await service.delete(actor)
    return ok(None, "Removed")


@router.post(
    "/test",
    response_model=APIResponse[SecondStepTestResponse],
    dependencies=_MANAGE,
    summary="Ask it about yourself",
    responses={**NOT_FOUND_RESPONSE, **VALIDATION_ERROR_RESPONSE},
)
async def test_second_step(
    request: SecondStepTest, http_request: Request, service: SecondStepServiceDep, actor: ActorDep
) -> APIResponse[SecondStepTestResponse]:
    message = await service.test(actor, request.code, client_ip(http_request))
    return ok(SecondStepTestResponse(message=message))
