"""Audit trail router.

GET  /audit/events   — page through events, newest first, with filters
GET  /audit/export   — the same events as a CSV file
POST /audit/verify   — walk the hash chain and report the first broken link
"""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response

from src.contracts.dto.audit.audit_event_dto import AuditEventDTO, AuditFilterDTO
from src.contracts.schemas.requests.common import PageParams
from src.contracts.schemas.responses.audit.audit_responses import (
    AuditEventResponse,
    ChainVerificationResponse,
)
from src.contracts.schemas.responses.common import (
    FORBIDDEN_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    APIResponse,
    PaginatedAPIResponse,
    ok,
)
from src.contracts.schemas.responses.dashboard.stats_responses import AuditStatsResponse
from src.core.permissions import AUDIT_VIEW
from src.dependencies.audit import AuditServiceDep
from src.dependencies.auth import ActorDep, require_permission
from src.routers.v1.audit.audit_csv import events_csv

router = APIRouter(prefix="/audit", tags=["audit"])


def _filters(
    action: Annotated[str | None, Query(max_length=80)] = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
    outcome: Literal["success", "failure"] | None = None,
    hide_views: bool = False,
    actor_id: uuid.UUID | None = None,
    object_id: uuid.UUID | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> AuditFilterDTO:
    return AuditFilterDTO(
        action=action,
        search=search,
        outcome=outcome,
        hide_views=hide_views,
        actor_id=actor_id,
        object_id=object_id,
        since=since,
        until=until,
    )


AuditFiltersDep = Annotated[AuditFilterDTO, Depends(_filters)]


def audit_event_response(dto: AuditEventDTO) -> AuditEventResponse:
    return AuditEventResponse(
        seq=dto.seq,
        id=dto.id,
        occurred_at=dto.occurred_at,
        actor_id=dto.actor_id,
        actor_name=dto.actor_name,
        action=dto.action,
        object_type=dto.object_type,
        object_id=dto.object_id,
        object_name=dto.object_name,
        outcome=dto.outcome,
        source_ip=dto.source_ip,
        details=dto.details,
        hash=dto.hash,
        safe_id=dto.safe_id,
    )


@router.get(
    "/events",
    response_model=PaginatedAPIResponse[AuditEventResponse],
    dependencies=[Depends(require_permission(AUDIT_VIEW))],
    summary="List audit events",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def list_events(
    service: AuditServiceDep,
    paging: Annotated[PageParams, Depends()],
    filters: AuditFiltersDep,
) -> PaginatedAPIResponse[AuditEventResponse]:
    rows, total = await service.list_events(filters, page=paging.page, page_size=paging.page_size)
    return PaginatedAPIResponse[AuditEventResponse](
        data=[audit_event_response(e) for e in rows],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.get(
    "/export",
    dependencies=[Depends(require_permission(AUDIT_VIEW))],
    summary="Download matching events as CSV (newest 50,000)",
    response_class=Response,
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def export_events(
    service: AuditServiceDep, filters: AuditFiltersDep, actor: ActorDep
) -> Response:
    return Response(
        events_csv(await service.export(actor, filters)),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="pamx-audit-trail.csv"'},
    )


@router.post(
    "/verify",
    response_model=APIResponse[ChainVerificationResponse],
    dependencies=[Depends(require_permission(AUDIT_VIEW))],
    summary="Verify the audit hash chain",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def verify_chain(service: AuditServiceDep) -> APIResponse[ChainVerificationResponse]:
    result = await service.verify_chain()
    return ok(
        ChainVerificationResponse(
            ok=result.ok,
            checked=result.checked,
            broken_at_seq=result.broken_at_seq,
            reason=result.reason,
        )
    )


@router.get(
    "/stats",
    response_model=APIResponse[AuditStatsResponse],
    dependencies=[Depends(require_permission(AUDIT_VIEW))],
    summary="KPI counts over the audit trail",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def audit_event_stats(service: AuditServiceDep) -> APIResponse[AuditStatsResponse]:
    return ok(AuditStatsResponse(**asdict(await service.stats())))
