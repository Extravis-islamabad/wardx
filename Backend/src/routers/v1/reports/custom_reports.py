"""Custom reports router: reports people put together themselves.

GET    /reports/custom/datasets    — what they can be about, with the columns
POST   /reports/custom/preview     — the first rows of a definition
POST   /reports/custom/export      — all its rows, as CSV
GET    /reports/custom             — the saved ones
POST   /reports/custom             — save one
PUT    /reports/custom/{report_id} — replace it
DELETE /reports/custom/{report_id} — remove it (not while a schedule makes it)
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response, status

from src.contracts.schemas.requests.reports.custom_report_requests import (
    CustomReportSave,
    ReportDefinition,
    ReportExport,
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
from src.contracts.schemas.responses.reports.custom_report_responses import (
    CustomReportResponse,
    ReportColumn,
    ReportDataset,
    ReportPreview,
)
from src.core.permissions import AUDIT_VIEW
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.reports import CustomReportServiceDep

_SAVE = {**CONFLICT_RESPONSE, **VALIDATION_ERROR_RESPONSE}

router = APIRouter(
    prefix="/reports/custom",
    tags=["reports"],
    dependencies=[Depends(require_permission(AUDIT_VIEW))],
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)


@router.get(
    "/datasets",
    response_model=APIResponse[list[ReportDataset]],
    summary="What custom reports can be about",
)
async def list_datasets(
    service: CustomReportServiceDep, actor: ActorDep
) -> APIResponse[list[ReportDataset]]:
    return ok([ReportDataset.model_validate(d) for d in service.datasets(actor)])


@router.post(
    "/preview",
    response_model=APIResponse[ReportPreview],
    summary="The first rows of a report",
    responses=VALIDATION_ERROR_RESPONSE,
)
async def preview_report(
    request: ReportDefinition, service: CustomReportServiceDep, actor: ActorDep
) -> APIResponse[ReportPreview]:
    columns, rows, more = await service.preview(actor, request.dto())
    return ok(
        ReportPreview(
            columns=[ReportColumn.model_validate(c) for c in columns],
            rows=[list(r) for r in rows],
            more=more,
        )
    )


@router.post(
    "/export",
    summary="A report as CSV",
    response_class=Response,
    responses=VALIDATION_ERROR_RESPONSE,
)
async def export_report(
    request: ReportExport, service: CustomReportServiceDep, actor: ActorDep
) -> Response:
    content = await service.export(actor, request.name, request.definition.dto())
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="pamx-report.csv"'},
    )


@router.get(
    "", response_model=APIResponse[list[CustomReportResponse]], summary="Saved custom reports"
)
async def list_custom_reports(
    service: CustomReportServiceDep,
) -> APIResponse[list[CustomReportResponse]]:
    return ok([CustomReportResponse.model_validate(r) for r in await service.reports()])


@router.post(
    "",
    response_model=APIResponse[CustomReportResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Save a custom report",
    responses=_SAVE,
)
async def create_custom_report(
    request: CustomReportSave, service: CustomReportServiceDep, actor: ActorDep
) -> APIResponse[CustomReportResponse]:
    saved = await service.save(
        actor,
        None,
        name=request.name,
        description=request.description,
        definition=request.definition.dto(),
    )
    return ok(CustomReportResponse.model_validate(saved))


@router.put(
    "/{report_id}",
    response_model=APIResponse[CustomReportResponse],
    summary="Replace a custom report",
    responses={**_SAVE, **NOT_FOUND_RESPONSE},
)
async def update_custom_report(
    report_id: uuid.UUID,
    request: CustomReportSave,
    service: CustomReportServiceDep,
    actor: ActorDep,
) -> APIResponse[CustomReportResponse]:
    saved = await service.save(
        actor,
        report_id,
        name=request.name,
        description=request.description,
        definition=request.definition.dto(),
    )
    return ok(CustomReportResponse.model_validate(saved))


@router.delete(
    "/{report_id}",
    response_model=APIResponse[None],
    summary="Remove a custom report",
    responses={**NOT_FOUND_RESPONSE, **CONFLICT_RESPONSE},
)
async def delete_custom_report(
    report_id: uuid.UUID, service: CustomReportServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.delete(actor, report_id)
    return ok(None, "Report removed")
