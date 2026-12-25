"""Users of SAP ABAP systems (NetWeaver, S/4HANA), over SAP's SOAP service for function modules,
certificate pinned (ROTATION.md).

SAP's own library for this is not free to pass on, so the ICF service /sap/bc/soap/rfc has to be
active. An account changes itself once a day at most. A reconcile account sets an initial password
and changes it at once in the user's name, because an administrator can set only that kind.
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from src.core.enums import Platform, Protocol
from src.rotation.drivers.base import (
    AccountRef,
    Credential,
    DriverContext,
    DriverError,
    Outcome,
    StepResult,
    TargetRef,
)
from src.rotation.drivers.pinned_tls import PinnedTlsDriver
from src.rotation.passwords import generate
from src.transport.esxi_api import tree
from src.transport.pinned_http import Lost, PinnedHttp, certificate_problem
from src.transport.routeros_api import pinned_context

_PATH = "/sap/bc/soap/rfc?sap-client="
_NAMESPACE = "urn:sap-com:document:sap:rfc:functions"
_ENVELOPE = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/">'
    '<SOAP-ENV:Body><rfc:{0} xmlns:rfc="' + _NAMESPACE + '">{1}</rfc:{0}>'
    "</SOAP-ENV:Body></SOAP-ENV:Envelope>"
)
# User types that sign in without a person: their passwords are never initial, and they may not
# change them themselves.
_TECHNICAL = {"B": "a system user", "S": "a service user"}
_EXCEPTIONS = {
    "CHANGE_NOT_ALLOWED": "SAP does not allow the change: at most one a day, and never by "
    "system and service users; those need a reconcile account",
    "PASSWORD_NOT_ALLOWED": "SAP's password rules refuse the new password",
    "PASSWORD_ATTEMPTS_LIMITED": "SAP has locked password changes after wrong tries",
}


class Refused(Exception):
    """SAP answered, and said no."""


class NotSignedIn(Refused):
    pass


@dataclass
class SapSession:
    login: Credential
    http: PinnedHttp
    client: str

    async def call(self, function: str, args: dict[str, str]) -> ElementTree.Element:
        """The function's answer. Refused, NotSignedIn or Lost."""
        proof = base64.b64encode(f"{self.login.username}:{self.login.secret}".encode()).decode()
        headers = {
            "Authorization": f"Basic {proof}",
            "Content-Type": "text/xml; charset=utf-8",
            "SOAPAction": _NAMESPACE,
        }
        inside = "".join(f"<{name}>{value}</{name}>" for name, value in args.items())
        body = _ENVELOPE.format(function, inside).encode()
        answer = await self.http.send("POST", _PATH + self.client, headers, body)
        # A failed login comes as 401, or as a page that says so.
        if answer.status == 401 or b"logon failed" in answer.body[:20000].lower():
            raise NotSignedIn("the login was refused")
        if answer.status in (403, 404):
            raise Refused(
                f"the service /sap/bc/soap/rfc is not active, or not allowed (HTTP {answer.status})"
                "; switch it on in transaction SICF"
            )
        try:
            root = tree(answer.body)
            if root.tag != "Envelope":
                raise ElementTree.ParseError("no SOAP")
        except ElementTree.ParseError as exc:
            raise Refused(f"it does not answer as SAP does (HTTP {answer.status})") from exc
        fault = root.find(".//Fault")
        if fault is not None:
            text = " ".join(" ".join(fault.itertext()).split())
            for name, meaning in _EXCEPTIONS.items():
                if name in text:
                    raise Refused(meaning)
            raise Refused(text[:300] or "a fault without a reason")
        for row in (*root.iterfind(".//RETURN"), *root.iterfind(".//RETURN/item")):
            if row.findtext("TYPE") in ("E", "A"):
                raise Refused((row.findtext("MESSAGE") or "an error without a text")[:300])
        return root

    async def close(self) -> None:
        await self.http.close()


class SapDriver(PinnedTlsDriver):
    platform = Platform.SAP
    # The address and port of the system's web server (ICM) or a web dispatcher.
    protocols = frozenset({Protocol.HTTPS})
    kept = "not needed: SAP stores the change at once"

    def _session(self, target: TargetRef, login: Credential, ctx: DriverContext) -> SapSession:
        self.require_pin(target)
        if not re.fullmatch(r"\d{3}", target.database or ""):
            detail = f"{target.name} has no SAP client, like 100. Nothing was sent."
            raise DriverError(self.result(ctx, Outcome.REFUSED, detail))
        ctx.transcript.add_secret(login.secret)
        http = PinnedHttp(
            target.address,
            target.port,
            pinned_context(target.pinned_tls_pem),
            connect=ctx.connect_timeout,
            read=ctx.command_timeout,
        )
        return SapSession(login, http, target.database)

    async def connect(self, target: TargetRef, login: Credential, ctx: DriverContext) -> SapSession:
        session = self._session(target, login, ctx)
        try:
            await self._ping(target, session, ctx)
        except BaseException:
            await session.close()
            raise
        ctx.transcript.write(
            f"[{target.name}:{target.port} client {session.client}, pinned certificate verified, "
            f"logged in as {login.username}]\n"
        )
        return session

    async def _ping(self, target: TargetRef, session: SapSession, ctx: DriverContext) -> None:
        name = session.login.username
        try:
            await session.call("RFC_PING", {})
        except Lost as exc:
            if why := certificate_problem(exc):
                raise await self.certificate_refused(target, ctx, why) from exc
            detail = f"{target.name}: {exc}"
            raise DriverError(self.result(ctx, Outcome.UNREACHABLE, detail)) from exc
        except NotSignedIn as exc:
            detail = f"{target.name} refused the login for {name}"
            raise DriverError(self.result(ctx, Outcome.AUTH_FAILED, detail)) from exc
        except Refused as exc:
            detail = f"{target.name}, {name}: {exc}"
            raise DriverError(self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)) from exc

    async def verify(
        self, target: TargetRef, account: AccountRef, secret: str, ctx: DriverContext
    ) -> StepResult:
        try:
            session = await self.connect(target, Credential(account.username, secret), ctx)
        except DriverError as exc:
            return exc.result
        await session.close()
        return self.result(ctx, Outcome.OK, f"logged in as {account.username} over TLS")

    async def change(
        self,
        session: SapSession,
        account: AccountRef,
        current: str | None,
        new: str,
        ctx: DriverContext,
    ) -> StepResult:
        if current is None:
            return await self.reconcile(session, account, new, ctx)
        ctx.transcript.add_secret(current)
        ctx.transcript.add_secret(new)
        try:
            await self._own(session, account, current, new, ctx)
        except Refused as exc:
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, f"SAP refused: {exc}")
        except Lost as exc:
            return self._no_answer(exc, ctx)
        return self.result(ctx, Outcome.OK, "password changed over TLS")

    async def _own(
        self,
        session: SapSession,
        account: AccountRef,
        current: str,
        new: str,
        ctx: DriverContext,
    ) -> None:
        ctx.transcript.write(f"SUSR_USER_CHANGE_PASSWORD_RFC({account.username}, ****, ****)\n")
        await session.call(
            "SUSR_USER_CHANGE_PASSWORD_RFC",
            {
                "BNAME": escape(account.username.upper()),
                "PASSWORD": escape(current),
                "NEW_PASSWORD": escape(new),
            },
        )

    async def reconcile(
        self, session: SapSession, account: AccountRef, new: str, ctx: DriverContext
    ) -> StepResult:
        ctx.transcript.add_secret(new)
        name = escape(account.username.upper())
        by = session.login.username
        try:
            found = await session.call("BAPI_USER_GET_DETAIL", {"USERNAME": name, "RETURN": ""})
        except Refused as exc:
            detail = f"{by} could not look up {account.username}: {exc}. Nothing was changed."
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)
        except Lost as exc:
            return self.result(ctx, Outcome.UNREACHABLE, f"connection lost: {exc}")
        technical = _TECHNICAL.get(found.findtext(".//LOGONDATA/USTYP") or "")
        first = new if technical else generate(self.default_policy, account.username)
        ctx.transcript.add_secret(first)
        ctx.transcript.write(f"BAPI_USER_CHANGE({account.username}, ****)\n")
        try:
            await session.call(
                "BAPI_USER_CHANGE",
                {
                    "USERNAME": name,
                    "PASSWORD": f"<BAPIPWD>{escape(first)}</BAPIPWD>",
                    "PASSWORDX": "<BAPIPWD>X</BAPIPWD>",
                    "RETURN": "",
                },
            )
        except Refused as exc:
            detail = f"{by} may not change {account.username}, or SAP refused: {exc}"
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)
        except Lost as exc:
            return self._no_answer(exc, ctx)
        if technical:
            return self.result(ctx, Outcome.OK, f"password set over TLS; it is {technical}")
        try:
            await self._own(session, account, first, new, ctx)
        except (Refused, Lost) as exc:
            # The old password is gone and nobody knows the one there is now.
            detail = (
                f"the user has an initial password PAMX did not keep, and the change to the new "
                f"one failed: {exc}. Reconcile again"
            )
            return self.result(ctx, Outcome.AMBIGUOUS, detail)
        return self.result(ctx, Outcome.OK, "password reset and changed over TLS")

    def _no_answer(self, exc: Lost, ctx: DriverContext) -> StepResult:
        outcome = Outcome.AMBIGUOUS if exc.sent else Outcome.UNREACHABLE
        return self.result(ctx, outcome, f"no answer to the change: {exc}")
