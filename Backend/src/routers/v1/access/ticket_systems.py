"""Ticket systems router: ServiceNow and BMC Remedy.

GET    /ticket-systems                  — every system
GET    /ticket-systems/options          — names, for a folder's approval policy
GET    /ticket-systems/remedy-forms     — the form and field names assumed for Remedy
POST   /ticket-systems                  — add one
PUT    /ticket-systems/{system_id}      — change it
DELETE /ticket-systems/{system_id}      — remove it (not while folders use it)
POST   /ticket-systems/{system_id}/test — what it says about one ticket
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from src.contracts.schemas.requests.access.ticket_system_requests import (
    TicketForm,
    TicketLookup,
    TicketSystemSave,
)
from src.contracts.schemas.responses.access.ticket_system_responses import (
    TicketLookupResponse,
    TicketSystemOption,
    TicketSystemResponse,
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
from src.core.permissions import POLICY_MANAGE, SAFES_MANAGE
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.tickets import TicketSystemServiceDep
from src.transport.tickets.remedy import DEFAULT_FORMS

_SAVE = {**CONFLICT_RESPONSE, **VALIDATION_ERROR_RESPONSE, **NOT_FOUND_RESPONSE}
_MANAGE = [Depends(require_permission(POLICY_MANAGE))]

router = APIRouter(
    prefix="/ticket-systems",
    tags=["ticket systems"],
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)


@router.get(
    "",
    response_model=APIResponse[list[TicketSystemResponse]],
    dependencies=_MANAGE,
    summary="List ticket systems",
)
async def list_ticket_systems(
    service: TicketSystemServiceDep,
) -> APIResponse[list[TicketSystemResponse]]:
    return ok([TicketSystemResponse.model_validate(s) for s in await service.systems()])


@router.get(
    "/options",
    response_model=APIResponse[list[TicketSystemOption]],
    dependencies=[Depends(require_permission(SAFES_MANAGE))],
    summary="Ticket systems a folder can ask",
)
async def ticket_system_options(
    service: TicketSystemServiceDep,
) -> APIResponse[list[TicketSystemOption]]:
    return ok([TicketSystemOption.model_validate(s) for s in await service.systems()])


@router.get(
    "/remedy-forms",
    response_model=APIResponse[list[TicketForm]],
    dependencies=_MANAGE,
    summary="Form and field names assumed for Remedy",
)
async def remedy_forms() -> APIResponse[list[TicketForm]]:
    return ok([TicketForm(**form) for form in DEFAULT_FORMS])


@router.post(
    "",
    response_model=APIResponse[TicketSystemResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=_MANAGE,
    summary="Add a ticket system",
    responses=_SAVE,
)
async def create_ticket_system(
    request: TicketSystemSave, service: TicketSystemServiceDep, actor: ActorDep
) -> APIResponse[TicketSystemResponse]:
    system = await service.save(actor, None, request.model_dump(mode="json"))
    return ok(TicketSystemResponse.model_validate(system))


@router.put(
    "/{system_id}",
    response_model=APIResponse[TicketSystemResponse],
    dependencies=_MANAGE,
    summary="Change a ticket system",
    responses=_SAVE,
)
async def update_ticket_system(
    system_id: uuid.UUID,
    request: TicketSystemSave,
    service: TicketSystemServiceDep,
    actor: ActorDep,
) -> APIResponse[TicketSystemResponse]:
    system = await service.save(actor, system_id, request.model_dump(mode="json"))
    return ok(TicketSystemResponse.model_validate(system))


@router.delete(
    "/{system_id}",
    response_model=APIResponse[None],
    dependencies=_MANAGE,
    summary="Remove a ticket system",
    responses={**NOT_FOUND_RESPONSE, **CONFLICT_RESPONSE},
)
async def delete_ticket_system(
    system_id: uuid.UUID, service: TicketSystemServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.delete(actor, system_id)
    return ok(None, "Ticket system removed")


@router.post(
    "/{system_id}/test",
    response_model=APIResponse[TicketLookupResponse],
    dependencies=_MANAGE,
    summary="What the system says about one ticket",
    responses={**NOT_FOUND_RESPONSE, **VALIDATION_ERROR_RESPONSE},
)
async def test_ticket_system(
    system_id: uuid.UUID, request: TicketLookup, service: TicketSystemServiceDep
) -> APIResponse[TicketLookupResponse]:
    ticket = await service.look_up(system_id, request.ticket)
    if ticket is None:
        return ok(TicketLookupResponse(found=False))
    return ok(
        TicketLookupResponse(
            found=True,
            number=ticket.number,
            state=ticket.state,
            open=ticket.open,
            assignee=ticket.assignee,
            summary=ticket.summary,
        )
    )
