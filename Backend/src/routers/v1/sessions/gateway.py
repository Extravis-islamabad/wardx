"""Gateway router — what the console shows about connecting, and host-key pins.

GET  /gateway/info                         — gateway host, port and login format
POST /accounts/{account_id}/desktop        — a one-use ticket to open a remote desktop
POST /accounts/{account_id}/desktop/client — the same for an RDP client of one's own
POST /targets/{target_id}/host-key/reset   — clear a target's pinned SSH host key
POST /targets/{target_id}/host-key/probe   — read the key a target presents now (no login)
POST /targets/{target_id}/host-key/accept  — pin it after comparing the fingerprint
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends

from src.contracts.schemas.requests.sessions.host_key_requests import HostKeyAccept
from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    FORBIDDEN_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.inventory.target_responses import TargetResponse
from src.contracts.schemas.responses.sessions.session_responses import (
    DesktopTicketResponse,
    GatewayInfoResponse,
    HostKeyProbeResponse,
    RdpClientResponse,
)
from src.core.config import get_settings
from src.core.enums import Protocol
from src.core.permissions import ACCESS_USE, INVENTORY_MANAGE
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.sessions import (
    DesktopTicketServiceDep,
    HostKeyServiceDep,
)
from src.dependencies.sites import GatewayHostKeyDep
from src.dependencies.tenant import TenantDep
from src.errors.exceptions import ConflictError
from src.gateway.naming import COMPANY_SEPARATOR, SEPARATOR
from src.routers.v1.inventory.targets import target_response

router = APIRouter(tags=["sessions"])


@router.get(
    "/gateway/info",
    response_model=APIResponse[GatewayInfoResponse],
    dependencies=[Depends(require_permission(ACCESS_USE))],
    summary="How to connect through the SSH gateway",
    responses={**UNAUTHORIZED_RESPONSE},
)
async def gateway_info(
    tenant: TenantDep, host_key: GatewayHostKeyDep
) -> APIResponse[GatewayInfoResponse]:
    s = get_settings()
    prefix = "" if tenant.is_default else f"{tenant.slug}{COMPANY_SEPARATOR}"
    return ok(
        GatewayInfoResponse(
            host=s.gateway_public_host,
            desktop=Protocol.RDP in s.screen_protocols,
            web=Protocol.HTTPS in s.screen_protocols,
            rdp_client=bool(s.rdp_door),
            port=s.gateway_port,
            host_key=host_key,
            login_format=f"{prefix}<you>{SEPARATOR}<account>{SEPARATOR}<target>",
        )
    )


@router.post(
    "/accounts/{account_id}/desktop",
    response_model=APIResponse[DesktopTicketResponse],
    dependencies=[Depends(require_permission(ACCESS_USE))],
    summary="A one-use ticket to open this account's remote desktop or web site in the browser",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
    },
)
async def desktop_ticket(
    account_id: uuid.UUID, service: DesktopTicketServiceDep, actor: ActorDep
) -> APIResponse[DesktopTicketResponse]:
    ticket, transfers = await service.issue(actor, account_id)
    settings = get_settings()
    return ok(
        DesktopTicketResponse(
            ticket=ticket,
            transfers=sorted(transfers & settings.desktop_transfers),
            file_max_bytes=settings.desktop_file_max_mb * 1_000_000,
        )
    )


@router.post(
    "/accounts/{account_id}/desktop/client",
    response_model=APIResponse[RdpClientResponse],
    dependencies=[Depends(require_permission(ACCESS_USE))],
    summary="Where and as whom an RDP client opens this account's remote desktop, once",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
    },
)
async def rdp_client(
    account_id: uuid.UUID, service: DesktopTicketServiceDep, actor: ActorDep
) -> APIResponse[RdpClientResponse]:
    settings = get_settings()
    if not settings.rdp_door:
        raise ConflictError("Opening desktops in an RDP client is not set up on this server")
    username = await service.issue_for_client(actor, account_id)
    return ok(
        RdpClientResponse(
            host=settings.gateway_public_host, port=settings.rdp_door, username=username
        )
    )


@router.post(
    "/targets/{target_id}/host-key/reset",
    response_model=APIResponse[TargetResponse],
    dependencies=[Depends(require_permission(INVENTORY_MANAGE))],
    summary="Clear a target's pinned SSH host key",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE, **NOT_FOUND_RESPONSE},
)
async def reset_host_key(
    target_id: uuid.UUID, service: HostKeyServiceDep, actor: ActorDep
) -> APIResponse[TargetResponse]:
    target = await service.reset(actor, target_id)
    return ok(target_response(target), "Host key cleared; the next session pins a new one")


@router.post(
    "/targets/{target_id}/host-key/probe",
    response_model=APIResponse[HostKeyProbeResponse],
    dependencies=[Depends(require_permission(INVENTORY_MANAGE))],
    summary="Read the SSH host key a target presents now (no login, nothing pinned)",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
    },
)
async def probe_host_key(
    target_id: uuid.UUID, service: HostKeyServiceDep, actor: ActorDep
) -> APIResponse[HostKeyProbeResponse]:
    probe = await service.probe(actor, target_id)
    return ok(
        HostKeyProbeResponse(
            target_id=probe.target_id,
            presented_fingerprint=probe.presented_fingerprint,
            key_type=probe.key_type,
            pinned_fingerprint=probe.pinned_fingerprint,
            matches_pin=probe.matches_pin,
            mismatch_at=probe.mismatch_at,
            mismatch_fingerprint=probe.mismatch_fingerprint,
        )
    )


@router.post(
    "/targets/{target_id}/host-key/accept",
    response_model=APIResponse[TargetResponse],
    dependencies=[Depends(require_permission(INVENTORY_MANAGE))],
    summary="Pin the presented key after comparing its fingerprint with the device",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def accept_host_key(
    target_id: uuid.UUID, request: HostKeyAccept, service: HostKeyServiceDep, actor: ActorDep
) -> APIResponse[TargetResponse]:
    target = await service.accept(actor, target_id, request.fingerprint)
    return ok(target_response(target), f"Pinned {target.ssh_host_key_fingerprint}")
