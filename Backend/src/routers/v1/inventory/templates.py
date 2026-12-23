"""Secret templates router: the fields accounts of a kind have.

GET    /templates                — every template
POST   /templates                — define one
PATCH  /templates/{template_id}  — change it
DELETE /templates/{template_id}  — remove it, once no account uses it
"""

from __future__ import annotations

import uuid
from dataclasses import asdict

from fastapi import APIRouter, Depends, status

from src.contracts.dto.inventory.template_dto import SecretTemplateDTO
from src.contracts.schemas.requests.inventory.template_requests import (
    TemplateCreate,
    TemplateUpdate,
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
from src.contracts.schemas.responses.inventory.template_responses import TemplateResponse
from src.core.permissions import INVENTORY_VIEW, TEMPLATES_MANAGE
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.inventory import TemplateServiceDep

router = APIRouter(prefix="/templates", tags=["inventory"])


def _to_response(dto: SecretTemplateDTO) -> TemplateResponse:
    return TemplateResponse(**asdict(dto))


@router.get(
    "",
    response_model=APIResponse[list[TemplateResponse]],
    dependencies=[Depends(require_permission(INVENTORY_VIEW))],
    summary="List secret templates",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def list_templates(service: TemplateServiceDep) -> APIResponse[list[TemplateResponse]]:
    return ok([_to_response(t) for t in await service.list()])


@router.post(
    "",
    response_model=APIResponse[TemplateResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(TEMPLATES_MANAGE))],
    summary="Define a secret template",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **CONFLICT_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def create_template(
    request: TemplateCreate, service: TemplateServiceDep, actor: ActorDep
) -> APIResponse[TemplateResponse]:
    return ok(_to_response(await service.create(actor, request.model_dump(mode="json"))))


@router.patch(
    "/{template_id}",
    response_model=APIResponse[TemplateResponse],
    dependencies=[Depends(require_permission(TEMPLATES_MANAGE))],
    summary="Change a secret template",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def update_template(
    template_id: uuid.UUID, request: TemplateUpdate, service: TemplateServiceDep, actor: ActorDep
) -> APIResponse[TemplateResponse]:
    asked = request.model_dump(mode="json")
    changes = {k: asked[k] for k in request.model_fields_set}
    return ok(_to_response(await service.update(actor, template_id, changes)))


@router.delete(
    "/{template_id}",
    response_model=APIResponse[None],
    dependencies=[Depends(require_permission(TEMPLATES_MANAGE))],
    summary="Delete a template no account uses",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
    },
)
async def delete_template(
    template_id: uuid.UUID, service: TemplateServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.delete(actor, template_id)
    return ok(None, "Template deleted")
