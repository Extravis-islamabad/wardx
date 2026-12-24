"""Duo's Auth API (v2 paths, v5 signatures): a request to the person's phone, or a passcode."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import re
from email.utils import formatdate
from typing import Any
from urllib.parse import quote

from src.transport.second_step import Refused, Unavailable
from src.transport.tickets.https_client import HttpsClient, TicketSystemError

HOST = re.compile(r"^api-[a-z0-9]{4,20}\.(duosecurity|duofederal)\.com$")
# Duo gives up on a request after a minute.
_PATIENCE = 75.0
_POLL_TIMEOUT = 40002
_REASONS = {
    "timeout": "Nobody answered the request on the phone",
    "fraud": "The request was reported as a fraud",
    "locked_out": "Duo has locked this person out",
}


def signature(
    key: str, *, date: str, method: str, host: str, path: str, query: str, body: bytes
) -> str:
    nothing = hashlib.sha512(b"").hexdigest()
    signed = "\n".join(
        [date, method, host.lower(), path, query, hashlib.sha512(body).hexdigest(), nothing]
    )
    return hmac.new(key.encode(), signed.encode(), hashlib.sha512).hexdigest()


def _client(host: str) -> HttpsClient:
    """Its own function for the tests, whose Duo is not at duosecurity.com."""
    return HttpsClient(f"https://{host}")


class Duo:
    def __init__(self, host: str, integration_key: str, secret_key: str) -> None:
        self._host, self._ikey, self._skey = host, integration_key, secret_key

    async def _call(
        self, method: str, path: str, params: dict[str, str] | None = None, wait: float = 15.0
    ) -> dict[str, Any]:
        params = params or {}
        query, body = "", b""
        headers = {"Date": formatdate()}
        if method == "POST":
            body = json.dumps(params, sort_keys=True, separators=(",", ":")).encode()
            headers["Content-Type"] = "application/json"
        else:
            query = "&".join(f"{quote(k, '~')}={quote(v, '~')}" for k, v in sorted(params.items()))
        signed = signature(
            self._skey,
            date=headers["Date"],
            method=method,
            host=self._host,
            path=path,
            query=query,
            body=body,
        )
        login = base64.b64encode(f"{self._ikey}:{signed}".encode()).decode()
        try:
            status, data = await _client(self._host).call(
                method,
                f"{path}?{query}" if query else path,
                {**headers, "Authorization": f"Basic {login}"},
                body or None,
                patience=wait,
            )
            said = json.loads(data)
        except TicketSystemError as exc:
            raise Unavailable(str(exc)) from exc
        except ValueError as exc:
            raise Unavailable(f"Duo answered {status} without JSON") from exc
        if isinstance(said, dict) and said.get("stat") == "OK":
            return said.get("response") or {}
        code = said.get("code") if isinstance(said, dict) else None
        if path.endswith("/auth_status") and code == _POLL_TIMEOUT:
            return {"result": "waiting"}
        reason = str(said.get("message") if isinstance(said, dict) else status)[:200]
        raise Unavailable(f"Duo refused PAMX's request: {reason} ({code or status})")

    async def check(self) -> None:
        """Whether the host and the keys are right."""
        await self._call("GET", "/auth/v2/check")

    async def ask(self, username: str, code: str, source_ip: str | None) -> str:
        """Returns how the person passed. No code: their phone is asked. Raises Refused or
        Unavailable."""
        where = {"ipaddr": source_ip} if source_ip else {}
        who = {"username": username}
        said = await self._call("POST", "/auth/v2/preauth", {**who, **where})
        allowed = said.get("result")
        if allowed == "allow":
            return "duo_policy"  # Duo's administrators let this person through without
        if allowed == "enroll":
            raise Refused("You are not set up in Duo yet. Ask your administrator")
        if allowed != "auth":
            raise Refused(str(said.get("status_msg") or "Duo does not let you sign in")[:300])
        if code:
            passed = await self._call(
                "POST", "/auth/v2/auth", {**who, **where, "factor": "passcode", "passcode": code}
            )
            return self._result(passed, "duo_code")
        begun = await self._call(
            "POST",
            "/auth/v2/auth",
            {
                **who,
                **where,
                "factor": "push",
                "device": "auto",
                "type": "PAMX sign-in",
                "async": "1",
            },
        )
        try:
            async with asyncio.timeout(_PATIENCE):
                while True:
                    said = await self._call(
                        "GET", "/auth/v2/auth_status", {"txid": str(begun.get("txid"))}, _PATIENCE
                    )
                    if said.get("result") != "waiting":
                        return self._result(said, "duo_push")
                    await asyncio.sleep(0.5)
        except TimeoutError as exc:
            raise Refused(_REASONS["timeout"]) from exc

    @staticmethod
    def _result(said: dict[str, Any], how: str) -> str:
        if said.get("result") == "allow":
            return how
        reason = _REASONS.get(str(said.get("status")))
        raise Refused(reason or str(said.get("status_msg") or "Duo said no")[:300])
