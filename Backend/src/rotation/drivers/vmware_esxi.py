"""Local users of a VMware ESXi host over its web services, certificate pinned (ROTATION.md).

An account changes itself with ChangePassword (ESXi 6.7 Update 2 and later); a reconcile account
needs the privilege Host.Local.ManageUserGroups. A vCenter keeps its users elsewhere: refused.
"""

from __future__ import annotations

import ssl
from dataclasses import dataclass

from src.core.enums import Platform, Protocol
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
from src.rotation.drivers.pinned_tls import PinnedTlsDriver
from src.transport.esxi_api import EsxiApi, Fault, Lost
from src.transport.routeros_api import pinned_context

_ROOT = ("ServiceInstance", "ServiceInstance")
_SYSTEM = {"dcui", "vpxuser"}


@dataclass
class EsxiSession:
    login: Credential
    api: EsxiApi
    sessions: tuple[str, str]
    accounts: tuple[str, str]
    directory: tuple[str, str]

    async def close(self) -> None:
        try:
            await self.api.call("Logout", self.sessions, [])
        except (Fault, Lost):
            pass  # a session nobody uses ends by itself
        await self.api.close()


def _certificate_problem(exc: BaseException | None) -> str | None:
    while exc is not None:
        if isinstance(exc, ssl.SSLCertVerificationError):
            return exc.verify_message
        exc = exc.__cause__ or exc.__context__
    return None


class VmwareEsxiDriver(PinnedTlsDriver):
    platform = Platform.VMWARE_ESXI
    # The same address, port and certificate as the host's own web page.
    protocols = frozenset({Protocol.HTTPS})
    kept = "not needed: the host stores the change at once"

    async def connect(
        self, target: TargetRef, login: Credential, ctx: DriverContext
    ) -> EsxiSession:
        self.require_pin(target)
        ctx.transcript.add_secret(login.secret)
        api = EsxiApi(
            target.address,
            target.port,
            pinned_context(target.pinned_tls_pem),
            connect=ctx.connect_timeout,
            read=ctx.command_timeout,
        )
        try:
            session = await self._sign_in(target, login, ctx, api)
        except BaseException:
            await api.close()
            raise
        ctx.transcript.write(
            f"[{target.name}:{target.port}, pinned certificate verified, "
            f"logged in as {login.username}]\n"
        )
        return session

    async def _sign_in(
        self, target: TargetRef, login: Credential, ctx: DriverContext, api: EsxiApi
    ) -> EsxiSession:
        def no(outcome: Outcome, detail: str) -> DriverError:
            return DriverError(self.result(ctx, outcome, detail))

        try:
            answer = await api.call("RetrieveServiceContent", _ROOT, [])
            found = {
                node.tag: (node.get("type") or "", node.text or "")
                for node in answer.findall(".//returnval/*")
            }
            if "accountManager" not in found or "sessionManager" not in found:
                raise no(
                    Outcome.REFUSED,
                    f"{target.name} is a vCenter, or no ESXi host; PAMX changes the local users "
                    "of ESXi hosts",
                )
            who = [("userName", login.username), ("password", login.secret)]
            await api.call("Login", found["sessionManager"], who)
        except Lost as exc:
            why = _certificate_problem(exc)
            if why:
                raise await self.certificate_refused(target, ctx, why) from exc
            raise no(Outcome.UNREACHABLE, f"{target.name}: {exc}") from exc
        except Fault as exc:
            if exc.kind == "InvalidLogin":
                # The host says the same when it has locked the user for a while.
                detail = f"{target.name} refused the login for {login.username}"
                raise no(Outcome.AUTH_FAILED, detail) from exc
            detail = f"{target.name}: {exc.kind}: {exc}"
            if exc.kind == "NoPermission":
                detail = (
                    f"{target.name} let {login.username} not in although the password is right: "
                    "it has no role there, or the host is in lockdown mode"
                )
            raise no(Outcome.REJECTED_BY_DEVICE, detail) from exc
        return EsxiSession(
            login,
            api,
            found["sessionManager"],
            found["accountManager"],
            found.get("userDirectory", ("UserDirectory", "ha-user-directory")),
        )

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
        session: EsxiSession,
        account: AccountRef,
        current: str | None,
        new: str,
        ctx: DriverContext,
    ) -> StepResult:
        if current is None:
            return await self.reconcile(session, account, new, ctx)
        ctx.transcript.add_secret(current)
        ctx.transcript.add_secret(new)
        ctx.transcript.write(f"ChangePassword({account.username}, ****, ****)\n")
        args = [("user", account.username), ("oldPassword", current), ("newPassword", new)]
        return await self._ask(session, account, ctx, "ChangePassword", args, version="6.7.2")

    async def reconcile(
        self, session: EsxiSession, account: AccountRef, new: str, ctx: DriverContext
    ) -> StepResult:
        ctx.transcript.add_secret(new)
        try:
            users = await self._users(session, account.username)
        except Fault as exc:
            detail = f"{session.login.username} may not look up the user: {exc.kind}: {exc}"
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, f"{detail}. Nothing was changed.")
        except Lost as exc:
            return self.result(ctx, Outcome.UNREACHABLE, f"connection lost: {exc}")
        if account.username not in users:
            detail = f"there is no local user {account.username}. Nothing was changed."
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)
        ctx.transcript.write(f"UpdateUser({account.username}, ****)\n")
        # The description goes along, so that it stays as it is.
        spec = [
            ("id", account.username),
            ("password", new),
            ("description", users[account.username]),
        ]
        return await self._ask(session, account, ctx, "UpdateUser", [("user", spec)])

    async def _ask(
        self,
        session: EsxiSession,
        account: AccountRef,
        ctx: DriverContext,
        method: str,
        args: list,
        *,
        version: str = "6.5",
    ) -> StepResult:
        try:
            await session.api.call(method, session.accounts, args, version=version)
        except Lost as exc:
            outcome = Outcome.AMBIGUOUS if exc.sent else Outcome.UNREACHABLE
            return self.result(ctx, outcome, f"no answer to the change: {exc}")
        except Fault as exc:
            why = f"{exc.kind}: {exc}"
            if exc.kind == "NoPermission":
                why = f"{session.login.username} may not change {account.username}"
            elif exc.kind in ("InvalidRequest", "MethodNotFound", "NotSupported"):
                why = (
                    "this version has no change by the user itself (it came with 6.7 Update 2); "
                    "give the account a reconcile account"
                )
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, f"the host refused: {why}")
        return self.result(ctx, Outcome.OK, "password changed over TLS")

    @staticmethod
    async def _users(session: EsxiSession, name: str = "") -> dict[str, str]:
        """Local users and their descriptions; all of them, or the one called ``name``."""
        asked = [
            ("searchStr", name),
            ("exactMatch", bool(name)),
            ("findUsers", True),
            ("findGroups", False),
        ]
        answer = await session.api.call("RetrieveUserGroups", session.directory, asked)
        return {
            node.findtext("principal") or "": node.findtext("fullName") or ""
            for node in answer.findall(".//returnval")
            if node.findtext("group") != "true"
        }

    async def list_accounts(self, session: EsxiSession, ctx: DriverContext) -> list[FoundAccount]:
        try:
            users = await self._users(session)
        except (Fault, Lost) as exc:
            detail = f"{session.login.username} may not list the users: {exc}"
            raise DriverError(self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)) from exc
        return [
            FoundAccount(name, privileged=name == "root", detail=text[:300] or None)
            for name, text in sorted(users.items())
            if name and name not in _SYSTEM
        ]
