"""Roles router: the built-in roles, and the custom ones administrators define.

GET    /roles            — every role with its permissions and how many people hold it
GET    /roles/catalog    — the permissions a custom role can hold, by module
POST   /roles            — define a custom role
PATCH  /roles/{role_id}  — change it (applies to its holders at once)
DELETE /roles/{role_id}  — remove it, once nobody holds it
"""

from __future__ import annotations

import uuid
from dataclasses import asdict

from fastapi import APIRouter, Depends, status

from src.contracts.dto.identity.role_dto import CustomRoleDTO
from src.contracts.schemas.requests.identity.role_requests import RoleCreate, RoleUpdate
from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    FORBIDDEN_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.identity.role_responses import (
    PermissionResponse,
    RoleResponse,
)
from src.core.config import get_settings
from src.core.enums import Role
from src.core.permission_catalog import CATALOG
from src.core.permissions import PLATFORM_ONLY, ROLE_PERMISSIONS, ROLES_MANAGE, USERS_MANAGE
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.identity import RoleServiceDep

router = APIRouter(prefix="/roles", tags=["roles"])

_BUILT_IN = {
    Role.ADMIN: ("Administrator", "Runs PAMX. Sees no secret without folder membership."),
    Role.APPROVER: ("Approver", "Uses credentials and decides access requests."),
    Role.AUDITOR: ("Auditor", "Reads everything that happened, changes nothing."),
    Role.USER: ("User", "Uses the credentials their folders give them."),
}


def _custom(dto: CustomRoleDTO) -> RoleResponse:
    return RoleResponse(
        id=dto.id,
        key=None,
        name=dto.name,
        description=dto.description,
        permissions=sorted(dto.permissions),
        requires_mfa=dto.requires_mfa,
        user_count=dto.user_count,
        updated_at=dto.updated_at,
    )


@router.get(
    "",
    response_model=APIResponse[list[RoleResponse]],
    dependencies=[Depends(require_permission(USERS_MANAGE, ROLES_MANAGE))],
    summary="List built-in and custom roles",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def list_roles(service: RoleServiceDep, actor: ActorDep) -> APIResponse[list[RoleResponse]]:
    custom, counts = await service.list()
    mfa_roles = get_settings().mfa_required_roles
    hidden = frozenset() if actor.platform else PLATFORM_ONLY
    built_in = [
        RoleResponse(
            id=None,
            key=role,
            name=name,
            description=description,
            permissions=sorted(ROLE_PERMISSIONS[role] - hidden),
            requires_mfa=role.value in mfa_roles,
            user_count=counts.get(role.value, 0),
            updated_at=None,
        )
        for role, (name, description) in _BUILT_IN.items()
    ]
    return ok(built_in + [_custom(r) for r in custom])


@router.get(
    "/catalog",
    response_model=APIResponse[list[PermissionResponse]],
    dependencies=[Depends(require_permission(USERS_MANAGE, ROLES_MANAGE))],
    summary="Permissions a custom role can hold",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def permission_catalog(actor: ActorDep) -> APIResponse[list[PermissionResponse]]:
    return ok(
        [
            PermissionResponse(**asdict(info))
            for info in CATALOG
            if actor.platform or info.codename not in PLATFORM_ONLY
        ]
    )


@router.post(
    "",
    response_model=APIResponse[RoleResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(ROLES_MANAGE))],
    summary="Define a custom role",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **CONFLICT_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def create_role(
    request: RoleCreate, service: RoleServiceDep, actor: ActorDep
) -> APIResponse[RoleResponse]:
    return ok(_custom(await service.create(actor, request.model_dump())))


@router.patch(
    "/{role_id}",
    response_model=APIResponse[RoleResponse],
    dependencies=[Depends(require_permission(ROLES_MANAGE))],
    summary="Change a custom role",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def update_role(
    role_id: uuid.UUID, request: RoleUpdate, service: RoleServiceDep, actor: ActorDep
) -> APIResponse[RoleResponse]:
    changes = request.model_dump(exclude_unset=True)
    return ok(_custom(await service.update(actor, role_id, changes)))


@router.delete(
    "/{role_id}",
    response_model=APIResponse[None],
    dependencies=[Depends(require_permission(ROLES_MANAGE))],
    summary="Delete a custom role nobody holds",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
    },
)
async def delete_role(
    role_id: uuid.UUID, service: RoleServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.delete(actor, role_id)
    return ok(None, "Role deleted")
