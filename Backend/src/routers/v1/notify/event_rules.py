"""Event rules router: what PAMX does by itself when something happens.

GET    /event-rules                — every rule
POST   /event-rules                — add one
PUT    /event-rules/{rule_id}      — replace it
DELETE /event-rules/{rule_id}      — remove it
POST   /event-rules/{rule_id}/test — send a test call to its web address

Notifications and web calls repeat the audit trail, so rules need ``audit.view`` too.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from src.contracts.schemas.requests.notify.event_rule_requests import EventRuleSave
from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    FORBIDDEN_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.notify.event_rule_responses import (
    EventRuleResponse,
    WebhookTestResponse,
)
from src.core.permissions import AUDIT_VIEW, POLICY_MANAGE
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.event_rules import EventRuleServiceDep, EventTaskServiceDep

_CREATE = {**CONFLICT_RESPONSE, **VALIDATION_ERROR_RESPONSE, **NOT_FOUND_RESPONSE}

router = APIRouter(
    prefix="/event-rules",
    tags=["event rules"],
    dependencies=[
        Depends(require_permission(POLICY_MANAGE)),
        Depends(require_permission(AUDIT_VIEW)),
    ],
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)


@router.get("", response_model=APIResponse[list[EventRuleResponse]], summary="List event rules")
async def list_event_rules(service: EventRuleServiceDep) -> APIResponse[list[EventRuleResponse]]:
    return ok([EventRuleResponse.model_validate(r) for r in await service.rules()])


@router.post(
    "",
    response_model=APIResponse[EventRuleResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Add an event rule",
    responses=_CREATE,
)
async def create_event_rule(
    request: EventRuleSave, service: EventRuleServiceDep, actor: ActorDep
) -> APIResponse[EventRuleResponse]:
    rule = await service.save(actor, None, request.model_dump())
    return ok(EventRuleResponse.model_validate(rule))


@router.put(
    "/{rule_id}",
    response_model=APIResponse[EventRuleResponse],
    summary="Replace an event rule",
    responses=_CREATE,
)
async def update_event_rule(
    rule_id: uuid.UUID, request: EventRuleSave, service: EventRuleServiceDep, actor: ActorDep
) -> APIResponse[EventRuleResponse]:
    rule = await service.save(actor, rule_id, request.model_dump())
    return ok(EventRuleResponse.model_validate(rule))


@router.delete(
    "/{rule_id}",
    response_model=APIResponse[None],
    summary="Remove an event rule",
    responses=NOT_FOUND_RESPONSE,
)
async def delete_event_rule(
    rule_id: uuid.UUID, service: EventRuleServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.delete(actor, rule_id)
    return ok(None, "Rule removed")


@router.post(
    "/{rule_id}/test",
    response_model=APIResponse[WebhookTestResponse],
    summary="Send a test call to the rule's web address",
    responses={**NOT_FOUND_RESPONSE, **VALIDATION_ERROR_RESPONSE},
)
async def test_event_rule(
    rule_id: uuid.UUID, service: EventRuleServiceDep, tasks: EventTaskServiceDep
) -> APIResponse[WebhookTestResponse]:
    problem = await tasks.try_webhook(await service.get(rule_id))
    return ok(WebhookTestResponse(ok=problem is None, problem=problem))
