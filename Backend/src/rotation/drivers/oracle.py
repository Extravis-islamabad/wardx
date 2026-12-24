"""Oracle Database users over TLS (TCPS), certificate pinned (ROTATION.md).

An account changes itself with the protocol's own password change, which no audit record or
trace of statements ever shows; a reconcile account needs ALTER USER. SYS is refused: it signs in
as SYSDBA only, and its password also lives in files on each server of a cluster.

Pure Python (python-oracledb in its thin mode): Oracle 12.1 and later, no Oracle client.
"""

from __future__ import annotations

import ssl
from typing import Any

import oracledb

from src.core.enums import Platform
from src.rotation.drivers.base import (
    AccountRef,
    Credential,
    DriverContext,
    DriverError,
    FoundAccount,
    Outcome,
    StepResult,
    TargetRef,
)
from src.rotation.drivers.pinned_tls import PinnedTlsDriver, TlsSession
from src.transport.routeros_api import pinned_context

_BAD_LOGIN = "ORA-01017"
# Oracle says these only when it knows the user; what they need is a person.
_WHY_NOT = {
    "ORA-28000": "is locked",
    "ORA-28001": "has an expired password; reset it through a reconcile account",
    "ORA-01045": "may not sign in (it lacks CREATE SESSION)",
    "DPY-3015": "has only an old kind of password that PAMX cannot sign in with; an administrator "
    "has to set it anew",
}
_NO_SERVICE = ("ORA-12505", "ORA-12514", "ORA-12521", "DPY-6001", "DPY-6003")
_LOST = (
    "DPY-1001",
    "DPY-4011",
    "DPY-4024",
    "DPY-6005",
    "DPY-6000",
    "ORA-03113",
    "ORA-03114",
    "ORA-03135",
    "ORA-12170",
    "ORA-12537",
    "ORA-12541",
    "ORA-12547",
    # Starting or stopping, or no room just now.
    "ORA-01033",
    "ORA-01034",
    "ORA-01089",
    "ORA-00018",
    "ORA-00020",
    "ORA-12516",
    "ORA-12519",
    "ORA-12520",
)
_NO_RIGHT = ("ORA-01031", "ORA-41900")
_MISSING = ("ORA-01918", "ORA-01435")


def _code(exc: BaseException) -> str:
    return getattr(exc.args[0], "full_code", "") if exc.args else ""


def _text(exc: BaseException) -> str:
    said = getattr(exc.args[0], "message", "") if exc.args else ""
    return (said or str(exc)).splitlines()[0][:300]


def _certificate_problem(exc: BaseException | None) -> str | None:
    while exc is not None:
        if isinstance(exc, ssl.SSLCertVerificationError):
            return exc.verify_message
        exc = exc.__cause__ or exc.__context__
    return None


def stored_name(username: str) -> str:
    """As the database has it: upper case, unless it was made in double quotes."""
    if len(username) > 2 and username[0] == username[-1] == '"':
        return username[1:-1]
    return username.upper()


class OracleDriver(PinnedTlsDriver):
    platform = Platform.ORACLE

    async def connect(self, target: TargetRef, login: Credential, ctx: DriverContext) -> TlsSession:
        self.require_pin(target)
        if not target.database:
            detail = f"{target.name} has no service name; fill it in on the target"
            raise DriverError(self.result(ctx, Outcome.REFUSED, detail))
        if stored_name(login.username) == "SYS":
            detail = "PAMX does not sign in as SYS; use a user that has ALTER USER"
            raise DriverError(self.result(ctx, Outcome.REFUSED, detail))
        ctx.transcript.add_secret(login.secret)
        try:
            conn = await oracledb.connect_async(
                user=login.username,
                password=login.secret,
                host=target.address,
                port=target.port,
                service_name=target.database,
                protocol="tcps",
                ssl_context=pinned_context(target.pinned_tls_pem),
                # Identity is the pinned certificate, not a host name.
                ssl_server_dn_match=False,
                tcp_connect_timeout=ctx.connect_timeout,
                retry_count=0,
                program="PAMX",
            )
        except (oracledb.Error, OSError) as exc:
            raise await self._login_failed(target, login, ctx, exc) from exc
        conn.call_timeout = int(ctx.command_timeout * 1000)
        ctx.transcript.write(
            f"[{target.name}:{target.port}/{target.database}, pinned certificate verified, "
            f"logged in as {login.username}]\n"
        )
        return TlsSession(login, conn)

    async def _login_failed(
        self, target: TargetRef, login: Credential, ctx: DriverContext, exc: BaseException
    ) -> DriverError:
        why = _certificate_problem(exc)
        if why:
            return await self.certificate_refused(target, ctx, why)
        code, detail = _code(exc), f"{target.name}: {_text(exc)}"
        outcome = Outcome.REJECTED_BY_DEVICE
        if code == _BAD_LOGIN:
            outcome = Outcome.AUTH_FAILED
            detail = f"{target.name} refused the login for {login.username}"
        elif code in _WHY_NOT:
            detail = f"{login.username} {_WHY_NOT[code]}"
        elif code in _NO_SERVICE:
            detail = f"{target.name} has no service {target.database}, or it is not running"
        elif code in _LOST or isinstance(exc, OSError):
            outcome = Outcome.UNREACHABLE
        return DriverError(self.result(ctx, outcome, detail))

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
        session: TlsSession,
        account: AccountRef,
        current: str | None,
        new: str,
        ctx: DriverContext,
    ) -> StepResult:
        if current is None:
            return await self.reconcile(session, account, new, ctx)
        ctx.transcript.add_secret(current)
        ctx.transcript.add_secret(new)
        ctx.transcript.write(f"[{account.username} changes its own password]\n")
        return await self._done(session, account, session.conn.changepassword(current, new), ctx)

    async def reconcile(
        self, session: TlsSession, account: AccountRef, new: str, ctx: DriverContext
    ) -> StepResult:
        ctx.transcript.add_secret(new)
        name = stored_name(account.username)
        # Nothing can be escaped inside Oracle's double quotes.
        if '"' in name + new or "\0" in name + new:
            detail = "a name or password with a double quote cannot be used. Nothing was changed."
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)
        if name == "SYS":
            detail = "PAMX does not change SYS. Nothing was changed."
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)
        ctx.transcript.write(f'ALTER USER "{name}" IDENTIFIED BY ****\n')
        sql = f'ALTER USER "{name}" IDENTIFIED BY "{new}"'
        return await self._done(session, account, session.conn.execute(sql), ctx)

    async def _done(
        self, session: TlsSession, account: AccountRef, asked: Any, ctx: DriverContext
    ) -> StepResult:
        try:
            await asked
        except (oracledb.Error, OSError) as exc:
            code, text = _code(exc), _text(exc)
            if code in _LOST or isinstance(exc, OSError):
                return self.result(ctx, Outcome.AMBIGUOUS, f"no answer to the change: {text}")
            if code in _MISSING:
                text = f"there is no user {stored_name(account.username)} in this service"
            elif code in _NO_RIGHT:
                text = f"{session.login.username} may not change {account.username}: {text}"
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, f"the server refused: {text}")
        return self.result(ctx, Outcome.OK, "password changed over TLS")

    async def list_accounts(self, session: TlsSession, ctx: DriverContext) -> list[FoundAccount]:
        try:
            rows = await session.conn.fetchall(
                "SELECT u.username, u.account_status, (SELECT COUNT(*) FROM dba_role_privs p "
                "WHERE p.grantee = u.username AND p.granted_role = 'DBA') FROM dba_users u "
                "WHERE u.oracle_maintained = 'N' OR u.username = 'SYSTEM' ORDER BY u.username"
            )
        except (oracledb.Error, OSError) as exc:
            detail = f"{session.login.username} may not list the users: {_text(exc)}"
            raise DriverError(self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)) from exc
        return [
            FoundAccount(
                str(name) if str(name).isupper() else f'"{name}"',
                privileged=bool(dba),
                detail=str(status).lower(),
            )
            for name, status, dba in rows
            if "LOCKED" not in str(status)
        ]
