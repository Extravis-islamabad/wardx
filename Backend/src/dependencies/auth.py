"""Current-user, actor and permission dependencies."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.contracts.dto.identity.user_dto import UserDTO
from src.core.activity import note_actor
from src.core.app_scope import app_may
from src.core.client_ip import source_ip
from src.core.config import get_settings
from src.core.context import Actor
from src.core.tenant import current_tenant
from src.dependencies.identity import AuthServiceDep, MfaServiceDep, UserGrantServiceDep
from src.errors.exceptions import ForbiddenError, MfaEnrollmentRequired, UnauthorizedError

_bearer = HTTPBearer(auto_error=False)


def client_ip(request: Request) -> str | None:
    """The person's address: the connection's, or the one a trusted proxy forwards."""
    return source_ip(request, get_settings().trusted_proxies)


# What a user whose role requires MFA may still reach before enrolling.
_MFA_ENROLMENT_PATHS = ("/api/v1/auth/me", "/api/v1/auth/mfa", "/api/v1/auth/logout")


async def get_current_user(
    request: Request,
    auth: AuthServiceDep,
    mfa: MfaServiceDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> UserDTO:
    if credentials is None:
        raise UnauthorizedError("Not authenticated")
    user = await auth.current_user(credentials.credentials, client_ip(request))
    kind = user.sign_in.app_kind
    if kind and not app_may(kind, request.method, request.url.path):
        raise ForbiddenError("This app may not do that. Use the PAMX console.")
    if (
        mfa.is_required(user)
        and not request.url.path.startswith(_MFA_ENROLMENT_PATHS)
        and not await mfa.is_enabled(user.id)
    ):
        raise MfaEnrollmentRequired("Your role requires MFA. Set it up to continue.")
    return user


CurrentUserDep = Annotated[UserDTO, Depends(get_current_user)]


async def get_actor(user: CurrentUserDep, request: Request, grants: UserGrantServiceDep) -> Actor:
    actor = Actor.of(user, client_ip(request), await grants.codenames(user.id))
    note_actor(actor)
    # A session belongs to one company. Nobody switches with a header, whatever their role.
    asked = request.headers.get("X-Active-Tenant-Id")
    if asked and asked != str(current_tenant().tenant_id):
        raise ForbiddenError("You are not signed in to that company")
    return actor


ActorDep = Annotated[Actor, Depends(get_actor)]


def require_permission(*codenames: str):
    """Dependency factory: the actor, if they hold ANY of the codenames (through their
    role or a direct grant).

    Use as ``dependencies=[Depends(require_permission("inventory.manage"))]`` and
    take ``ActorDep`` in the handler when it needs the actor; FastAPI resolves
    ``get_actor`` once per request.
    """

    async def _check(actor: ActorDep) -> Actor:
        if not any(actor.can(c) for c in codenames):
            raise ForbiddenError(f"Missing required permission: {', '.join(codenames)}")
        return actor

    # Read by the route-coverage security test: which codenames this gate enforces.
    _check.permission_codenames = codenames  # type: ignore[attr-defined]
    return _check
