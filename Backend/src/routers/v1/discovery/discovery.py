"""Discovery router: scans, what they found and the rules that act on it.

GET    /discovery/sources                  — every source
POST   /discovery/sources                  — add one
PUT    /discovery/sources/{source_id}      — replace it
DELETE /discovery/sources/{source_id}      — remove it and what it found
POST   /discovery/sources/{source_id}/scan — scan now (the scheduler starts it)
GET    /discovery/findings                 — what was found
POST   /discovery/findings/import          — bring findings into PAMX
POST   /discovery/findings/status          — ignore them, or stop ignoring them
GET    /discovery/rules                    — every rule, in the order they are tried
POST   /discovery/rules                    — add one
PUT    /discovery/rules/{rule_id}          — replace it
DELETE /discovery/rules/{rule_id}          — remove it
"""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status

from src.contracts.dto.discovery.discovery_dto import FindingFilterDTO
from src.contracts.schemas.requests.common import PageParams
from src.contracts.schemas.requests.discovery.discovery_requests import (
    FindingsImport,
    FindingsStatus,
    RuleSave,
    SourceSave,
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
from src.contracts.schemas.responses.discovery.discovery_responses import (
    FindingResponse,
    ImportResponse,
    RuleResponse,
    SourceResponse,
)
from src.core.permissions import INVENTORY_MANAGE
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.discovery import DiscoveryServiceDep

_READ = {**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE}
_CREATE = {**CONFLICT_RESPONSE, **VALIDATION_ERROR_RESPONSE}
_CHANGE = {**_CREATE, **NOT_FOUND_RESPONSE}

router = APIRouter(
    prefix="/discovery",
    tags=["discovery"],
    dependencies=[Depends(require_permission(INVENTORY_MANAGE))],
    responses=_READ,
)


@router.get("/sources", response_model=APIResponse[list[SourceResponse]], summary="List sources")
async def list_sources(service: DiscoveryServiceDep) -> APIResponse[list[SourceResponse]]:
    return ok([SourceResponse.model_validate(s) for s in await service.sources()])


@router.post(
    "/sources",
    response_model=APIResponse[SourceResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Add a source",
    responses=_CREATE,
)
async def create_source(
    request: SourceSave, service: DiscoveryServiceDep, actor: ActorDep
) -> APIResponse[SourceResponse]:
    source = await service.save_source(actor, None, request.model_dump())
    return ok(SourceResponse.model_validate(source))


@router.put(
    "/sources/{source_id}",
    response_model=APIResponse[SourceResponse],
    summary="Replace a source",
    responses=_CHANGE,
)
async def update_source(
    source_id: uuid.UUID, request: SourceSave, service: DiscoveryServiceDep, actor: ActorDep
) -> APIResponse[SourceResponse]:
    source = await service.save_source(actor, source_id, request.model_dump())
    return ok(SourceResponse.model_validate(source))


@router.delete(
    "/sources/{source_id}",
    response_model=APIResponse[None],
    summary="Remove a source and what it found",
    responses=NOT_FOUND_RESPONSE,
)
async def delete_source(
    source_id: uuid.UUID, service: DiscoveryServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.delete_source(actor, source_id)
    return ok(None, "Source removed")


@router.post(
    "/sources/{source_id}/scan",
    response_model=APIResponse[SourceResponse],
    status_code=status.HTTP_202_ACCEPTED,
    summary="Scan a source now",
    responses={**NOT_FOUND_RESPONSE, **CONFLICT_RESPONSE},
)
async def scan_source(
    source_id: uuid.UUID, service: DiscoveryServiceDep, actor: ActorDep
) -> APIResponse[SourceResponse]:
    return ok(SourceResponse.model_validate(await service.scan_now(actor, source_id)))


@router.get(
    "/findings", response_model=PaginatedAPIResponse[FindingResponse], summary="What was found"
)
async def list_findings(
    service: DiscoveryServiceDep,
    paging: Annotated[PageParams, Depends()],
    finding_status: Annotated[
        Literal["new", "imported", "ignored"] | None, Query(alias="status")
    ] = None,
    kind: Literal["target", "account"] | None = None,
    source_id: uuid.UUID | None = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
) -> PaginatedAPIResponse[FindingResponse]:
    rows, total = await service.findings(
        FindingFilterDTO(finding_status, kind, source_id, search),
        page=paging.page,
        page_size=paging.page_size,
    )
    return PaginatedAPIResponse[FindingResponse](
        data=[FindingResponse.model_validate(r) for r in rows],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.post(
    "/findings/import",
    response_model=APIResponse[ImportResponse],
    summary="Bring findings into PAMX",
    responses=VALIDATION_ERROR_RESPONSE,
)
async def import_findings(
    request: FindingsImport, service: DiscoveryServiceDep, actor: ActorDep
) -> APIResponse[ImportResponse]:
    imported, problems = await service.import_findings(actor, request.ids, request.safe_id)
    return ok(ImportResponse(imported=imported, problems=problems))


@router.post(
    "/findings/status", response_model=APIResponse[int], summary="Ignore or restore findings"
)
async def set_findings_status(
    request: FindingsStatus, service: DiscoveryServiceDep, actor: ActorDep
) -> APIResponse[int]:
    return ok(await service.set_status(actor, request.ids, request.status))


@router.get("/rules", response_model=APIResponse[list[RuleResponse]], summary="List rules")
async def list_rules(service: DiscoveryServiceDep) -> APIResponse[list[RuleResponse]]:
    return ok([RuleResponse.model_validate(r) for r in await service.rules()])


@router.post(
    "/rules",
    response_model=APIResponse[RuleResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Add a rule",
    responses=_CREATE,
)
async def create_rule(
    request: RuleSave, service: DiscoveryServiceDep, actor: ActorDep
) -> APIResponse[RuleResponse]:
    rule = await service.save_rule(actor, None, request.model_dump())
    return ok(RuleResponse.model_validate(rule))


@router.put(
    "/rules/{rule_id}",
    response_model=APIResponse[RuleResponse],
    summary="Replace a rule",
    responses=_CHANGE,
)
async def update_rule(
    rule_id: uuid.UUID, request: RuleSave, service: DiscoveryServiceDep, actor: ActorDep
) -> APIResponse[RuleResponse]:
    rule = await service.save_rule(actor, rule_id, request.model_dump())
    return ok(RuleResponse.model_validate(rule))


@router.delete(
    "/rules/{rule_id}",
    response_model=APIResponse[None],
    summary="Remove a rule",
    responses=NOT_FOUND_RESPONSE,
)
async def delete_rule(
    rule_id: uuid.UUID, service: DiscoveryServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.delete_rule(actor, rule_id)
    return ok(None, "Rule removed")
