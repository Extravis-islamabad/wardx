"""Pass phrases of IBM z/OS users (RACF) through z/OSMF's REST services, certificate pinned
(ROTATION.md).

An account changes itself with z/OSMF's own service for that; a reconcile account issues the TSO
command ALTUSER there. PAMX makes pass phrases only: a password has 8 characters at most, which
is too weak. The account must have a phrase already.
"""

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass
from typing import Any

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
from src.transport.pinned_http import Answer, Lost, PinnedHttp, certificate_problem
from src.transport.routeros_api import pinned_context

_LOGIN = "/zosmf/services/authenticate"
_TSO = "/zosmf/tsoApp/v1/tso"
_CSRF = {"X-CSRF-ZOSMF-HEADER": "PAMX"}
_USER = re.compile(r"[A-Z#$@][A-Z0-9#$@]{0,7}")
_MESSAGE = re.compile(r"\b(ICH\d+I|IRR\d+I|IKJ\d+I)\b.*")
# "RESUME ignored, the user is not revoked": as it should be.
_HARMLESS = {"ICH21019I"}
# ALTUSER goes on after these, so part of the change may be done.
_PARTLY = {"ICH21005I", "ICH21007I"}
_REASONS = {
    (8, 12): "its pass phrase has expired; the person has to choose a new one",
    (8, 28): "the user is revoked",
    (8, 16): "RACF's rules refuse the new pass phrase, or the last change is too recent",
    (8, 2): "z/OSMF could not change it; does the user have a pass phrase, not only a password?",
    (4, 4): "RACF does not know the user",
}


@dataclass
class ZosSession:
    login: Credential
    http: PinnedHttp
    cookies: str

    async def close(self) -> None:
        try:
            await self.http.send("DELETE", _LOGIN, {**_CSRF, "Cookie": self.cookies})
        except Lost:
            pass  # a token nobody uses runs out by itself
        await self.http.close()


def _said(answer: Answer) -> dict[str, Any]:
    try:
        said = json.loads(answer.body)
    except ValueError:
        return {}
    return said if isinstance(said, dict) else {}


def _why(answer: Answer) -> str:
    said = _said(answer)
    codes = said.get("returnCode"), said.get("reasonCode")
    text = str(said.get("message") or said.get("reason") or "")[:300]
    known = _REASONS.get(codes)
    return known or f"HTTP {answer.status}, codes {codes[0]}/{codes[1]} {text}".strip()


class IbmZosDriver(PinnedTlsDriver):
    platform = Platform.IBM_ZOS
    # The address and port of z/OSMF.
    protocols = frozenset({Protocol.HTTPS})
    kept = "not needed: RACF stores the change at once"

    async def connect(self, target: TargetRef, login: Credential, ctx: DriverContext) -> ZosSession:
        self.require_pin(target)
        ctx.transcript.add_secret(login.secret)
        http = PinnedHttp(
            target.address,
            target.port,
            pinned_context(target.pinned_tls_pem),
            connect=ctx.connect_timeout,
            read=ctx.command_timeout,
        )
        try:
            cookies = await self._sign_in(target, login, ctx, http)
        except BaseException:
            await http.close()
            raise
        ctx.transcript.write(
            f"[{target.name}:{target.port}, pinned certificate verified, "
            f"logged in to z/OSMF as {login.username}]\n"
        )
        return ZosSession(login, http, cookies)

    async def _sign_in(
        self, target: TargetRef, login: Credential, ctx: DriverContext, http: PinnedHttp
    ) -> str:
        proof = base64.b64encode(f"{login.username}:{login.secret}".encode()).decode()
        headers = {
            **_CSRF,
            "Authorization": f"Basic {proof}",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        try:
            answer = await http.send("POST", _LOGIN, headers)
        except Lost as exc:
            if why := certificate_problem(exc):
                raise await self.certificate_refused(target, ctx, why) from exc
            detail = f"{target.name}: {exc}"
            raise DriverError(self.result(ctx, Outcome.UNREACHABLE, detail)) from exc
        said = _said(answer)
        codes = said.get("returnCode"), said.get("reasonCode")
        if answer.status == 200 and codes[0] == 0 and answer.cookies:
            return "; ".join(answer.cookies)
        if answer.status == 401 and codes == (8, 1):
            # z/OSMF says no more unless it is set to "Display error details when login fails".
            detail = f"{target.name} refused the login for {login.username}"
            raise DriverError(self.result(ctx, Outcome.AUTH_FAILED, detail))
        detail = f"{target.name} did not let {login.username} in: {_why(answer)}"
        if "returnCode" not in said:
            detail = (
                f"{target.name} does not answer as z/OSMF does (HTTP {answer.status}); "
                "it needs z/OS 2.4 with APAR PH34912, or later"
            )
        raise DriverError(self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail))

    async def verify(
        self, target: TargetRef, account: AccountRef, secret: str, ctx: DriverContext
    ) -> StepResult:
        try:
            session = await self.connect(target, Credential(account.username, secret), ctx)
        except DriverError as exc:
            return exc.result
        await session.close()
        return self.result(ctx, Outcome.OK, f"logged in to z/OSMF as {account.username}")

    async def change(
        self,
        session: ZosSession,
        account: AccountRef,
        current: str | None,
        new: str,
        ctx: DriverContext,
    ) -> StepResult:
        if current is None:
            return await self.reconcile(session, account, new, ctx)
        ctx.transcript.add_secret(current)
        ctx.transcript.add_secret(new)
        ctx.transcript.write(f"PUT {_LOGIN} {account.username}\n")
        body = {"userID": account.username, "oldPwd": current, "newPwd": new}
        answer = await self._put(session, _LOGIN, body, ctx)
        if isinstance(answer, StepResult):
            return answer
        if answer.status == 200 and _said(answer).get("returnCode") == 0:
            return self.result(ctx, Outcome.OK, "pass phrase changed through z/OSMF")
        return self.result(ctx, Outcome.REJECTED_BY_DEVICE, f"refused: {_why(answer)}")

    async def reconcile(
        self, session: ZosSession, account: AccountRef, new: str, ctx: DriverContext
    ) -> StepResult:
        ctx.transcript.add_secret(new)
        user = account.username.upper()
        if not _USER.fullmatch(user):
            detail = f"{account.username} is no z/OS user ID. Nothing was sent."
            return self.result(ctx, Outcome.REFUSED, detail)
        phrase = new.replace("'", "''")
        ctx.transcript.add_secret(phrase)
        command = f"ALTUSER {user} PHRASE('{phrase}') NOEXPIRED RESUME"
        ctx.transcript.write(f"{command}\n")
        answer = await self._put(session, _TSO, {"tsoCmd": command}, ctx)
        if isinstance(answer, StepResult):
            return answer
        said = _said(answer)
        lines = [
            str(row.get("message", ""))
            for row in said.get("cmdResponse") or []
            if isinstance(row, dict)
        ]
        ctx.transcript.write("\n".join(lines)[:2000] + "\n")
        if answer.status != 200 or "cmdResponse" not in said:
            detail = f"{session.login.username} could not issue TSO commands: {_why(answer)}"
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)
        # No return code comes with it: silence is success, and the engine logs in afterwards.
        told = {m[1]: m[0].strip() for line in lines if (m := _MESSAGE.search(line))}
        bad = {code: text for code, text in told.items() if code not in _HARMLESS}
        if bad:
            outcome = Outcome.AMBIGUOUS if bad.keys() <= _PARTLY else Outcome.REJECTED_BY_DEVICE
            return self.result(ctx, outcome, "RACF said: " + "; ".join(bad.values())[:400])
        return self.result(ctx, Outcome.OK, "pass phrase set (ALTUSER)")

    async def _put(
        self, session: ZosSession, path: str, body: dict[str, str], ctx: DriverContext
    ) -> Answer | StepResult:
        headers = {**_CSRF, "Content-Type": "application/json", "Cookie": session.cookies}
        try:
            return await session.http.send("PUT", path, headers, json.dumps(body).encode())
        except Lost as exc:
            outcome = Outcome.AMBIGUOUS if exc.sent else Outcome.UNREACHABLE
            return self.result(ctx, outcome, f"no answer to the change: {exc}")
