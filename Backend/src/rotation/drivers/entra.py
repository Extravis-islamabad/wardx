"""What the two Azure drivers share: signing in to Microsoft Entra ID, and Microsoft Graph.

The address of the target is the tenant: one of its domains, or its id.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

from src.rotation.drivers.base import (
    Credential,
    DriverContext,
    DriverError,
    Outcome,
    StepResult,
    TargetRef,
)
from src.transport import cloud_http

LOGIN = "https://login.microsoftonline.com"
GRAPH = "https://graph.microsoft.com"
_TENANT = re.compile(r"(?=.{4,253}$)[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+|[0-9A-Fa-f-]{36}")
GUID = re.compile(r"[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}")
_BAD_SECRET = {7000215, 7000222}


def refused(detail: str, outcome: Outcome = Outcome.REFUSED) -> DriverError:
    return DriverError(StepResult(outcome, detail[:400]))


async def _call(
    method: str, url: str, headers: dict[str, str], body: bytes | None, seconds: float
) -> tuple[int, dict[str, Any]]:
    try:
        status, data = await cloud_http.call(method, url, headers, body, timeout=seconds)
        said = json.loads(data or b"{}")
    except cloud_http.CloudUnreachable as exc:
        raise refused(str(exc), Outcome.UNREACHABLE) from exc
    except ValueError as exc:
        host = url.split("/")[2]
        raise refused(f"{host} gave no answer", Outcome.UNREACHABLE) from exc
    if status == 429 or status >= 500:
        raise refused(f"{url.split('/')[2]} is busy ({status})", Outcome.UNREACHABLE)
    return status, said if isinstance(said, dict) else {}


async def ask_token(
    target: TargetRef, form: dict[str, str], seconds: float
) -> tuple[str | None, int, str]:
    """An access token, or None with Microsoft's number (AADSTS...) and words for why not."""
    tenant = target.address.strip(".")
    if not _TENANT.fullmatch(tenant):
        raise refused(
            f"{target.name}: the address has to be the tenant, like contoso.onmicrosoft.com, "
            "or its id"
        )
    status, said = await _call(
        "POST",
        f"{LOGIN}/{tenant}/oauth2/v2.0/token",
        {"Content-Type": "application/x-www-form-urlencoded"},
        urlencode(form).encode(),
        seconds,
    )
    if status == 200 and said.get("access_token"):
        return said["access_token"], 0, ""
    codes = said.get("error_codes") or [0]
    words = str(said.get("error_description") or said.get("error") or status).splitlines()[0]
    return None, int(codes[0]), words.split(" Trace ID")[0]


@dataclass
class GraphSession:
    login: Credential
    token: str
    timeout: float

    async def ask(
        self, method: str, path: str, body: dict | None = None
    ) -> tuple[int, dict[str, Any], str]:
        """Status, answer, and Microsoft's words when it refused."""
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        sent = json.dumps(body).encode() if body is not None else None
        url = path if path.startswith(f"{GRAPH}/") else f"{GRAPH}/v1.0{path}"
        status, data = await _call(method, url, headers, sent, self.timeout)
        error = data.get("error")
        return status, data, error.get("message", "") if isinstance(error, dict) else ""

    async def pages(self, path: str, what: str) -> AsyncIterator[dict[str, Any]]:
        while path:
            status, data, says = await self.ask("GET", path)
            if status != 200:
                raise refused(
                    f"Microsoft Graph refused to list {what} ({status}). {says}",
                    Outcome.REJECTED_BY_DEVICE,
                )
            for one in data.get("value", []):
                yield one
            path = data.get("@odata.nextLink") or ""

    async def close(self) -> None:
        return None


async def sign_in(target: TargetRef, login: Credential, ctx: DriverContext) -> GraphSession:
    """As an application, with its client secret."""
    if not GUID.fullmatch(login.username):
        raise refused(f"{login.username[:60]} is not the id of an application (client id)")
    ctx.transcript.add_secret(login.secret)
    form = {
        "grant_type": "client_credentials",
        "client_id": login.username,
        "client_secret": login.secret,
        "scope": f"{GRAPH}/.default",
    }
    token, code, words = await ask_token(target, form, ctx.command_timeout)
    if token is None:
        if code in _BAD_SECRET:
            raise refused(
                f"Entra ID refused the secret of application {login.username} (AADSTS{code})",
                Outcome.AUTH_FAILED,
            )
        raise refused(f"Entra ID: {words}", Outcome.REJECTED_BY_DEVICE)
    ctx.transcript.add_secret(token)
    return GraphSession(login, token, ctx.command_timeout)
