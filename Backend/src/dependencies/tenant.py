"""The request's tenant (company), and with it the database the request works on.

- A signed-in request: the company its token was issued in. Tokens are signed, so a caller
  cannot name another.
- Signing in: the company code typed with the user name.
- An application asking for a token: the code in front of its client id (``acme/app-1``).

No code, or a token without a company, means the default company. A company that is
suspended or gone refuses every token issued in it.
"""

from __future__ import annotations

import base64
import binascii
import json
from typing import Annotated, Any

from fastapi import Depends, Request

from src.core.activity import note_tenant
from src.core.config import get_settings, resolve_jwt_secret
from src.core.security import token_tenant
from src.core.tenant import DEFAULT_TENANT, TenantContext, enter_tenant
from src.errors.exceptions import UnauthorizedError
from src.services.platform.tenant_registry import registry
from src.services.provider.provider_errors import InvalidToken

_API = "/api/v1"
_LOGIN = f"{_API}/auth/login"
# These prove who they are with a token in the body.
_BODY_TOKENS = {
    f"{_API}/auth/refresh": "refresh_token",
    f"{_API}/auth/mfa/verify": "mfa_token",
}
_PROVIDER = f"{_API}/provider/"
_PROVIDER_TOKEN = f"{_PROVIDER}token"
COMPANY_SEPARATOR = "/"


async def _body(request: Request) -> dict[str, Any]:
    # Starlette keeps the body, so the route still reads it.
    try:
        data = json.loads(await request.body() or b"{}")
    except ValueError:
        return {}  # the route answers 422
    return data if isinstance(data, dict) else {}


def _authorization(request: Request, scheme: str) -> str | None:
    given, _, value = request.headers.get("Authorization", "").partition(" ")
    return value.strip() if given.lower() == scheme else None


async def _of_token(token: Any, *, app: bool = False) -> TenantContext:
    if not isinstance(token, str) or not token:
        return DEFAULT_TENANT
    tenant_id = token_tenant(token, secret=resolve_jwt_secret(get_settings()), app=app)
    if tenant_id is None:
        return DEFAULT_TENANT
    tenant = await registry.by_id(tenant_id)
    if tenant is None:
        raise (
            InvalidToken("Invalid or expired token")
            if app
            else UnauthorizedError("Session is no longer valid")
        )
    return tenant.context()


async def _of_login(request: Request) -> TenantContext:
    company = (await _body(request)).get("company")
    if not isinstance(company, str) or not company.strip():
        return DEFAULT_TENANT
    tenant = await registry.by_code(company)
    request.state.unknown_company = tenant is None
    return tenant.context() if tenant else DEFAULT_TENANT


async def _of_client(request: Request) -> TenantContext:
    # The JSON body wins when both are sent; HTTP Basic is the alternative.
    client_id = (await _body(request)).get("client_id")
    if client_id is None and (basic := _authorization(request, "basic")):
        try:
            client_id = base64.b64decode(basic).decode().partition(":")[0]
        except (binascii.Error, UnicodeDecodeError):
            client_id = None
    if not isinstance(client_id, str):
        return DEFAULT_TENANT
    request.state.client_id = client_id
    code, separator, rest = client_id.partition(COMPANY_SEPARATOR)
    tenant = await registry.by_code(code) if separator else None
    if tenant is None:
        return DEFAULT_TENANT  # an unknown client there, if the code was wrong
    request.state.client_id = rest
    return tenant.context()


async def get_tenant(request: Request) -> TenantContext:
    path = request.url.path
    request.state.unknown_company = False
    request.state.client_id = None
    if path == _LOGIN:
        tenant = await _of_login(request)
    elif path == _PROVIDER_TOKEN:
        tenant = await _of_client(request)
    elif path in _BODY_TOKENS:
        tenant = await _of_token((await _body(request)).get(_BODY_TOKENS[path]))
    else:
        tenant = await _of_token(_authorization(request, "bearer"), app=path.startswith(_PROVIDER))
    enter_tenant(tenant)
    note_tenant(tenant)
    return tenant


TenantDep = Annotated[TenantContext, Depends(get_tenant)]
