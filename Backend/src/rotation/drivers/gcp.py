"""Google Cloud: who can sign in to a project, and its computers (DISCOVERY.md), and new keys of
service accounts (CLOUD_KEYS.md).

The login is a service account: its e-mail address is the user name, its key file (JSON) the
password. For looking around, the role Viewer with Security Reviewer is enough; changing keys takes
Service Account Key Admin on the service account.
"""

from __future__ import annotations

import base64
import json
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlencode

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from src.core.enums import Platform, Protocol
from src.rotation.drivers.base import (
    AccountRef,
    Capability,
    Credential,
    DriverContext,
    DriverError,
    FoundAccount,
    FoundSystem,
    Identity,
    Issued,
    Outcome,
    StepResult,
    TargetRef,
)
from src.rotation.policy import PasswordPolicy, platform_default
from src.transport import cloud_http

_DOMAIN = "googleapis.com"
# Never the address in the key file: the key goes only to Google.
_TOKEN = f"https://oauth2.{_DOMAIN}/token"
_SCOPE = f"https://www.{_DOMAIN}/auth/cloud-platform.read-only"
_FULL_SCOPE = f"https://www.{_DOMAIN}/auth/cloud-platform"
_PROJECT = re.compile(r"[a-z][a-z0-9.:-]{4,62}")
_ADMIN_ROLES = {
    "roles/owner",
    "roles/editor",
    "roles/iam.securityAdmin",
    "roles/resourcemanager.projectIamAdmin",
}


def _refused(detail: str, outcome: Outcome = Outcome.REFUSED) -> DriverError:
    return DriverError(StepResult(outcome, detail[:400]))


@dataclass
class GcpSession:
    project: str
    token: str
    timeout: float
    login: Credential

    async def change(self, method: str, url: str) -> tuple[int, dict[str, Any], str]:
        """With a token that may change things: status, answer and Google's own words."""
        token = await _token(self.login, _FULL_SCOPE, self.timeout)
        headers = {"Authorization": f"Bearer {token[1]}", "Content-Type": "application/json"}
        body = b"{}" if method == "POST" else None
        status, data = await _call(method, url, headers, body, self.timeout)
        error = data.get("error")
        return status, data, error.get("message", "") if isinstance(error, dict) else ""

    async def ask(self, method: str, url: str, what: str) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        status, data = await _call(
            method, url, headers, b"{}" if method == "POST" else None, self.timeout
        )
        if status == 200:
            return data
        error = data.get("error")
        says = error.get("message", "") if isinstance(error, dict) else ""
        busy = status == 429 or status >= 500
        raise _refused(
            f"Google Cloud refused to list {what} of {self.project} ({status}). {says}",
            Outcome.UNREACHABLE if busy else Outcome.REJECTED_BY_DEVICE,
        )

    async def pages(self, url: str, what: str) -> AsyncIterator[dict[str, Any]]:
        token = ""
        while True:
            query = f"?{urlencode({'pageToken': token})}" if token else ""
            page = await self.ask("GET", url + query, what)
            yield page
            token = page.get("nextPageToken") or ""
            if not token:
                return

    async def close(self) -> None:
        return None


async def _call(
    method: str, url: str, headers: dict[str, str], body: bytes | None, seconds: float
) -> tuple[int, dict[str, Any]]:
    try:
        status, data = await cloud_http.call(method, url, headers, body, timeout=seconds)
        said = json.loads(data or b"{}")
    except cloud_http.CloudUnreachable as exc:
        raise _refused(str(exc), Outcome.UNREACHABLE) from exc
    except ValueError as exc:
        host = url.split("/")[2]
        raise _refused(f"{host} gave no answer", Outcome.UNREACHABLE) from exc
    return status, said if isinstance(said, dict) else {}


async def _token(login: Credential, scope: str, seconds: float) -> tuple[str, str]:
    """The key's project, and an access token for the scope."""
    try:
        key = json.loads(login.secret)
        email, project, private = key["client_email"], key["project_id"], key["private_key"]
        if not _PROJECT.fullmatch(project):
            raise ValueError("project_id")
        now = int(time.time())
        claims = {"iss": email, "scope": scope, "aud": _TOKEN, "iat": now, "exp": now + 600}
        proof = jwt.encode(
            claims, private, algorithm="RS256", headers={"kid": key.get("private_key_id", "")}
        )
    except (ValueError, KeyError, TypeError, AttributeError, jwt.PyJWTError) as exc:
        raise _refused(
            "The stored secret is not the key file (JSON) of a Google Cloud service account"
        ) from exc
    if email.lower() != login.username.lower():
        raise _refused(f"The stored key belongs to {email}, not to {login.username}")
    grant = "urn:ietf:params:oauth:grant-type:jwt-bearer"
    body = urlencode({"grant_type": grant, "assertion": proof}).encode()
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    status, said = await _call("POST", _TOKEN, headers, body, seconds)
    if status in (400, 401):
        raise _refused(
            f"Google Cloud refused the login of {email} ({said.get('error', status)})",
            Outcome.AUTH_FAILED,
        )
    if status != 200 or not said.get("access_token"):
        raise _refused(f"Google Cloud gave no access ({status})", Outcome.UNREACHABLE)
    return project, said["access_token"]


def _key_part(secret: str, name: str) -> str:
    try:
        return str(json.loads(secret)[name])
    except (ValueError, KeyError, TypeError):
        return ""


class GcpDriver:
    platform = Platform.GCP
    protocols = frozenset({Protocol.API})
    identities: frozenset[Identity] = frozenset()
    capabilities = frozenset(
        {
            Capability.VERIFY,
            Capability.CHANGE_SELF,
            Capability.CHANGE_VIA_RECONCILE,
            Capability.ISSUED,
        }
    )
    # Google's keys carry no name: one of an attempt that broke off cannot be told from others.
    asks_again = False
    default_policy: PasswordPolicy = platform_default(Platform.GCP)

    async def connect(self, target: TargetRef, login: Credential, ctx: DriverContext) -> GcpSession:
        if target.address.lower().strip(".") != _DOMAIN:
            raise _refused(f"{target.name}: the address has to be {_DOMAIN}")
        ctx.transcript.add_secret(_key_part(login.secret, "private_key"))
        project, token = await _token(login, _SCOPE, ctx.command_timeout)
        ctx.transcript.add_secret(token)
        return GcpSession(project, token, ctx.command_timeout, login)

    async def verify(
        self, target: TargetRef, account: AccountRef, secret: str, ctx: DriverContext
    ) -> StepResult:
        try:
            await self.connect(target, Credential(account.username, secret), ctx)
        except DriverError as exc:
            return exc.result
        return StepResult(Outcome.OK, f"Google Cloud accepts the key of {account.username}")

    @staticmethod
    def wrong_secret(current: str) -> str:
        """The key file with another private key in it."""
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()
        return json.dumps({**json.loads(current), "private_key": pem})

    @staticmethod
    def _keys_url(account: AccountRef) -> str:
        whose = quote(account.username, safe="@")
        return f"https://iam.{_DOMAIN}/v1/projects/-/serviceAccounts/{whose}/keys"

    async def issue(
        self, session: GcpSession, account: AccountRef, ctx: DriverContext
    ) -> tuple[StepResult, Issued | None]:
        try:
            status, data, says = await session.change("POST", self._keys_url(account))
        except DriverError as exc:
            lost = exc.result.outcome == Outcome.UNREACHABLE
            outcome = Outcome.AMBIGUOUS if lost else exc.result.outcome
            return StepResult(outcome, exc.result.detail), None
        if status != 200:
            outcome = Outcome.AMBIGUOUS if status >= 500 else Outcome.REJECTED_BY_DEVICE
            detail = f"Google Cloud made no new key for {account.username} ({status}). {says}"
            return StepResult(outcome, detail[:400]), None
        try:
            secret = base64.b64decode(data["privateKeyData"], validate=True).decode()
            ident = json.loads(secret)["private_key_id"]
            ctx.transcript.add_secret(json.loads(secret)["private_key"])
        except (ValueError, KeyError, TypeError):
            return StepResult(Outcome.AMBIGUOUS, "Google Cloud answered without a key"), None
        return StepResult(Outcome.OK, f"Google Cloud made key {ident}"), Issued(secret)

    async def take_off(
        self,
        session: GcpSession,
        account: AccountRef,
        value: str,
        kept: str | None,
        ctx: DriverContext,
    ) -> StepResult:
        ident = _key_part(value, "private_key_id")
        if not re.fullmatch(r"[0-9a-f]{8,64}", ident):
            return StepResult(Outcome.OK, "PAMX had no key before, so it removed none")
        try:
            status, _, says = await session.change("DELETE", f"{self._keys_url(account)}/{ident}")
        except DriverError as exc:
            return exc.result
        if status == 200:
            return StepResult(Outcome.OK, f"key {ident} deleted")
        if status == 404:
            return StepResult(Outcome.OK, f"Google Cloud has no key {ident} any more")
        busy = status == 429 or status >= 500
        outcome = Outcome.UNREACHABLE if busy else Outcome.REJECTED_BY_DEVICE
        detail = f"Google Cloud did not delete key {ident} ({status}). {says}"
        return StepResult(outcome, detail[:400])

    async def list_accounts(self, session: GcpSession, ctx: DriverContext) -> list[FoundAccount]:
        """The project's service accounts, and the people its access policy names."""
        roles: dict[str, set[str]] = {}
        policy = await session.ask(
            "POST",
            f"https://cloudresourcemanager.{_DOMAIN}/v1/projects/{session.project}:getIamPolicy",
            "the access",
        )
        for binding in policy.get("bindings", []):
            for member in binding.get("members", []):
                roles.setdefault(member.lower(), set()).add(binding.get("role", ""))
        found = {
            who.partition(":")[2]: FoundAccount(
                who.partition(":")[2], bool(held & _ADMIN_ROLES), "person"
            )
            for who, held in roles.items()
            if who.startswith("user:")
        }
        async for page in session.pages(
            f"https://iam.{_DOMAIN}/v1/projects/{session.project}/serviceAccounts",
            "the service accounts",
        ):
            for one in page.get("accounts", []):
                if email := "" if one.get("disabled") else one.get("email", ""):
                    held = roles.get(f"serviceaccount:{email.lower()}", set())
                    found[email] = FoundAccount(email, bool(held & _ADMIN_ROLES), "service account")
        return list(found.values())

    async def list_systems(self, session: GcpSession, ctx: DriverContext) -> list[FoundSystem]:
        found = []
        async for page in session.pages(
            f"https://compute.{_DOMAIN}/compute/v1/projects/{session.project}/aggregated/instances",
            "the computers",
        ):
            for zone in page.get("items", {}).values():
                for one in zone.get("instances", []):
                    ports = one.get("networkInterfaces") or [{}]
                    if not (address := ports[0].get("networkIP")):
                        continue
                    licenses = " ".join(
                        x for disk in one.get("disks", []) for x in disk.get("licenses", [])
                    )
                    where = one.get("zone", "").rpartition("/")[2]
                    found.append(
                        FoundSystem(
                            address,
                            ", ".join(x for x in (one.get("name"), where) if x)[:300],
                            windows="windows" in licenses.lower(),
                        )
                    )
        return found
