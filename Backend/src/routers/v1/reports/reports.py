"""Reports router: what PAMX reports by itself, and the files it made.

GET    /reports/schedules                    — every scheduled report
POST   /reports/schedules                    — add one
PUT    /reports/schedules/{schedule_id}      — replace it
DELETE /reports/schedules/{schedule_id}      — remove it and its files
POST   /reports/schedules/{schedule_id}/run  — make it now (the scheduler starts it)
GET    /reports/files                        — the files, newest first
GET    /reports/files/{file_id}/download     — one file, as CSV
GET    /reports/readers                      — who may receive reports
"""

from __future__ import annotations

import re
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from src.contracts.schemas.requests.common import PageParams
from src.contracts.schemas.requests.reports.report_requests import ScheduleSave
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
from src.contracts.schemas.responses.reports.report_responses import (
    ReaderResponse,
    ReportFileResponse,
    ScheduleResponse,
)
from src.core.permissions import AUDIT_VIEW
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.reports import ReportServiceDep

_CREATE = {**CONFLICT_RESPONSE, **VALIDATION_ERROR_RESPONSE}

router = APIRouter(
    prefix="/reports",
    tags=["reports"],
    dependencies=[Depends(require_permission(AUDIT_VIEW))],
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)


@router.get(
    "/schedules", response_model=APIResponse[list[ScheduleResponse]], summary="Scheduled reports"
)
async def list_schedules(service: ReportServiceDep) -> APIResponse[list[ScheduleResponse]]:
    return ok([ScheduleResponse.model_validate(s) for s in await service.schedules()])


@router.post(
    "/schedules",
    response_model=APIResponse[ScheduleResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Add a scheduled report",
    responses=_CREATE,
)
async def create_schedule(
    request: ScheduleSave, service: ReportServiceDep, actor: ActorDep
) -> APIResponse[ScheduleResponse]:
    return ok(
        ScheduleResponse.model_validate(await service.save(actor, None, request.model_dump()))
    )


@router.put(
    "/schedules/{schedule_id}",
    response_model=APIResponse[ScheduleResponse],
    summary="Replace a scheduled report",
    responses={**_CREATE, **NOT_FOUND_RESPONSE},
)
async def update_schedule(
    schedule_id: uuid.UUID, request: ScheduleSave, service: ReportServiceDep, actor: ActorDep
) -> APIResponse[ScheduleResponse]:
    saved = await service.save(actor, schedule_id, request.model_dump())
    return ok(ScheduleResponse.model_validate(saved))


@router.delete(
    "/schedules/{schedule_id}",
    response_model=APIResponse[None],
    summary="Remove a scheduled report and its files",
    responses=NOT_FOUND_RESPONSE,
)
async def delete_schedule(
    schedule_id: uuid.UUID, service: ReportServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.delete(actor, schedule_id)
    return ok(None, "Report removed")


@router.post(
    "/schedules/{schedule_id}/run",
    response_model=APIResponse[ScheduleResponse],
    status_code=status.HTTP_202_ACCEPTED,
    summary="Make a report now",
    responses={**NOT_FOUND_RESPONSE, **CONFLICT_RESPONSE},
)
async def run_schedule(
    schedule_id: uuid.UUID, service: ReportServiceDep, actor: ActorDep
) -> APIResponse[ScheduleResponse]:
    return ok(ScheduleResponse.model_validate(await service.run_now(actor, schedule_id)))


@router.get(
    "/files", response_model=PaginatedAPIResponse[ReportFileResponse], summary="Finished reports"
)
async def list_files(
    service: ReportServiceDep,
    paging: Annotated[PageParams, Depends()],
    schedule_id: uuid.UUID | None = None,
) -> PaginatedAPIResponse[ReportFileResponse]:
    rows, total = await service.files(schedule_id, page=paging.page, page_size=paging.page_size)
    return PaginatedAPIResponse[ReportFileResponse](
        data=[ReportFileResponse.model_validate(r) for r in rows],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.get(
    "/files/{file_id}/download",
    summary="Download a finished report (CSV)",
    response_class=Response,
    responses=NOT_FOUND_RESPONSE,
)
async def download_file(file_id: uuid.UUID, service: ReportServiceDep, actor: ActorDep) -> Response:
    file, content = await service.download(actor, file_id)
    slug = re.sub(r"[^a-z0-9]+", "-", file.name.lower()).strip("-") or "report"
    name = f"pamx-{slug}-{file.created_at:%Y-%m-%d}.csv"
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get(
    "/readers", response_model=APIResponse[list[ReaderResponse]], summary="Who may receive reports"
)
async def list_readers(service: ReportServiceDep) -> APIResponse[list[ReaderResponse]]:
    return ok([ReaderResponse.model_validate(r) for r in await service.readers()])
