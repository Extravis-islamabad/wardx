"""Users of vCenter Single Sign-On, like administrator@vsphere.local, certificate pinned
(ROTATION.md).

An account changes itself; a reconcile account is a member of Administrators in the same domain.
"""

from __future__ import annotations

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
from src.transport.esxi_api import Args, Fault
from src.transport.pinned_http import Lost, certificate_problem
from src.transport.routeros_api import pinned_context
from src.transport.vcenter_sso import VcenterSso

_USUAL = "vsphere.local"
_MOST = 5000


def split(username: str) -> tuple[str, str]:
    name, _, domain = username.partition("@")
    return name, domain.lower() or _USUAL


@dataclass
class SsoSession:
    login: Credential
    sso: VcenterSso
    domain: str

    async def close(self) -> None:
        await self.sso.close()


class VmwareVcenterDriver(PinnedTlsDriver):
    platform = Platform.VMWARE_VCENTER
    # The same address, port and certificate as the vSphere Client.
    protocols = frozenset({Protocol.HTTPS})
    kept = "not needed: vCenter stores the change at once"

    async def connect(self, target: TargetRef, login: Credential, ctx: DriverContext) -> SsoSession:
        session = await self._prove(target, login, ctx)
        try:
            await session.sso.sign_in()
        except (Fault, Lost) as exc:
            await session.close()
            detail = f"{target.name} let {login.username} in, but not to administer users: {exc}"
            raise DriverError(self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)) from exc
        except BaseException:
            await session.close()
            raise
        return session

    async def _prove(self, target: TargetRef, login: Credential, ctx: DriverContext) -> SsoSession:
        """A token for the name and password: that is the login."""
        self.require_pin(target)
        ctx.transcript.add_secret(login.secret)
        name, domain = split(login.username)
        sso = VcenterSso(
            target.address,
            target.port,
            pinned_context(target.pinned_tls_pem),
            domain,
            connect=ctx.connect_timeout,
            read=ctx.command_timeout,
        )
        try:
            await sso.token(f"{name}@{domain}", login.secret)
        except BaseException as exc:
            await sso.close()
            if isinstance(exc, Lost | Fault):
                raise await self._not_in(target, login, ctx, exc) from exc
            raise
        ctx.transcript.write(
            f"[{target.name}:{target.port}, pinned certificate verified, "
            f"logged in as {name}@{domain}]\n"
        )
        return SsoSession(login, sso, domain)

    async def _not_in(
        self, target: TargetRef, login: Credential, ctx: DriverContext, exc: Lost | Fault
    ) -> DriverError:
        if isinstance(exc, Lost):
            if why := certificate_problem(exc):
                return await self.certificate_refused(target, ctx, why)
            return DriverError(self.result(ctx, Outcome.UNREACHABLE, f"{target.name}: {exc}"))
        said = str(exc).lower()
        # Locked and expired users are told apart only by the text.
        wrong = "invalid credentials" in said or "failedauthentication" in said.replace(" ", "")
        if wrong and "expired" not in said and "locked" not in said:
            detail = f"{target.name} refused the login for {login.username}"
            return DriverError(self.result(ctx, Outcome.AUTH_FAILED, detail))
        detail = f"{target.name} did not let {login.username} in: {exc}"
        return DriverError(self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail))

    async def verify(
        self, target: TargetRef, account: AccountRef, secret: str, ctx: DriverContext
    ) -> StepResult:
        try:
            session = await self._prove(target, Credential(account.username, secret), ctx)
        except DriverError as exc:
            return exc.result
        await session.close()
        return self.result(ctx, Outcome.OK, f"logged in as {account.username} over TLS")

    async def change(
        self,
        session: SsoSession,
        account: AccountRef,
        current: str | None,
        new: str,
        ctx: DriverContext,
    ) -> StepResult:
        if current is None:
            return await self.reconcile(session, account, new, ctx)
        ctx.transcript.add_secret(current)
        ctx.transcript.add_secret(new)
        # It changes whoever is signed in.
        if split(session.login.username) != split(account.username):
            detail = f"signed in as {session.login.username}. Nothing was changed."
            return self.result(ctx, Outcome.REFUSED, detail)
        return await self._ask(
            session, account, ctx, "ResetSelfLocalPersonUserPassword", [("newPassword", new)]
        )

    async def reconcile(
        self, session: SsoSession, account: AccountRef, new: str, ctx: DriverContext
    ) -> StepResult:
        ctx.transcript.add_secret(new)
        name, domain = split(account.username)
        if domain != session.domain:
            detail = (
                f"{session.login.username} is of another domain than {account.username}. "
                "Nothing was changed."
            )
            return self.result(ctx, Outcome.REFUSED, detail)
        args: Args = [("userName", name), ("newPassword", new)]
        return await self._ask(session, account, ctx, "ResetLocalPersonUserPassword", args)

    async def _ask(
        self, session: SsoSession, account: AccountRef, ctx: DriverContext, method: str, args: Args
    ) -> StepResult:
        ctx.transcript.write(f"{method}({account.username}, ****)\n")
        try:
            await session.sso.call(method, session.sso.services["principalManagementService"], args)
        except Lost as exc:
            outcome = Outcome.AMBIGUOUS if exc.sent else Outcome.UNREACHABLE
            return self.result(ctx, outcome, f"no answer to the change: {exc}")
        except Fault as exc:
            why = f"{exc.kind}: {exc}"
            if "NoPermission" in exc.kind:
                why = f"{session.login.username} may not change {account.username}"
            elif "InvalidPrincipal" in exc.kind:
                why = f"there is no user {account.username}"
            elif "PasswordPolicy" in exc.kind:
                why = f"its password policy does not allow the new password ({exc})"
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, f"vCenter refused: {why}")
        return self.result(ctx, Outcome.OK, "password changed over TLS")

    async def list_accounts(self, session: SsoSession, ctx: DriverContext) -> list[FoundAccount]:
        criteria: Args = [("searchString", ""), ("domain", session.domain)]
        try:
            answer = await session.sso.call(
                "FindPersonUsers",
                session.sso.services["principalDiscoveryService"],
                [("criteria", criteria), ("limit", str(_MOST))],
            )
        except (Fault, Lost, KeyError) as exc:
            detail = f"{session.login.username} may not list the users: {exc}"
            raise DriverError(self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)) from exc
        return [
            FoundAccount(
                f"{name}@{session.domain}",
                privileged=name.lower() == "administrator",
                detail=(user.findtext("details/description") or "")[:300] or None,
            )
            for user in answer.findall(".//returnval")
            if (name := user.findtext("id/name"))
        ]
