"""People of a Microsoft Entra ID tenant (Azure): passwords (CLOUD_KEYS.md).

The user name is the sign-in name (someone@contoso.com). Always through a reconcile account, an
application of the tenant: it sets the password with Microsoft Graph, and it is the application the
person's password is checked with.
"""

from __future__ import annotations

from urllib.parse import quote

from src.core.enums import Platform, Protocol
from src.rotation.drivers import entra
from src.rotation.drivers.base import (
    AccountRef,
    Capability,
    Credential,
    DriverContext,
    DriverError,
    Identity,
    Outcome,
    StepResult,
    TargetRef,
)
from src.rotation.drivers.entra import GraphSession
from src.rotation.policy import PasswordPolicy, platform_default

_WRONG = {50126}
# Microsoft asks for more only after the password was right: a second factor, a policy.
_RIGHT_BUT_MORE = {50072, 50074, 50076, 50079, 50158, 53000, 53001, 53003}
_WHY_NOT = {
    50034: "is not in this tenant",
    50053: "is locked for a while after wrong sign-ins, or PAMX's address is blocked",
    50055: "has an expired password",
    50056: "has no password in this tenant; it may sign in through another system",
    50057: "is disabled",
}


class AzureUserDriver:
    platform = Platform.AZURE
    protocols = frozenset({Protocol.API})
    identities: frozenset[Identity] = frozenset()
    capabilities = frozenset(
        {Capability.VERIFY, Capability.CHANGE_VIA_RECONCILE, Capability.HELPED}
    )
    default_policy: PasswordPolicy = platform_default(Platform.AZURE)

    async def connect(
        self, target: TargetRef, login: Credential, ctx: DriverContext
    ) -> GraphSession:
        return await entra.sign_in(target, login, ctx)

    async def verify(
        self, target: TargetRef, account: AccountRef, secret: str, ctx: DriverContext
    ) -> StepResult:
        if ctx.helper is None or not entra.GUID.fullmatch(ctx.helper.username):
            detail = (
                "The password of a person is checked with an application of the tenant: "
                "link one as the reconcile account"
            )
            return StepResult(Outcome.REFUSED, detail)
        ctx.transcript.add_secret(ctx.helper.secret)
        form = {
            "grant_type": "password",
            "client_id": ctx.helper.username,
            "client_secret": ctx.helper.secret,
            "username": account.username,
            "password": secret,
            "scope": "openid",
        }
        try:
            token, code, words = await entra.ask_token(target, form, ctx.command_timeout)
        except DriverError as exc:
            return exc.result
        if token is not None:
            return StepResult(Outcome.OK, f"Entra ID accepts the password of {account.username}")
        if code in _RIGHT_BUT_MORE:
            detail = f"The password is right; Entra ID also asks for more (AADSTS{code})"
            return StepResult(Outcome.OK, detail)
        if code in _WRONG:
            detail = f"Entra ID refused the password of {account.username} (AADSTS{code})"
            return StepResult(Outcome.AUTH_FAILED, detail)
        detail = ctx.transcript.redact(f"Entra ID: {words}")
        if code in _WHY_NOT:
            detail = f"{account.username} {_WHY_NOT[code]} (AADSTS{code})"
        return StepResult(Outcome.REJECTED_BY_DEVICE, detail[:400])

    async def reconcile(
        self, session: GraphSession, account: AccountRef, new: str, ctx: DriverContext
    ) -> StepResult:
        profile = {"password": new, "forceChangePasswordNextSignIn": False}
        try:
            status, _, says = await session.ask(
                "PATCH", f"/users/{quote(account.username, safe='@')}", {"passwordProfile": profile}
            )
        except DriverError as exc:
            lost = exc.result.outcome == Outcome.UNREACHABLE
            outcome = Outcome.AMBIGUOUS if lost else exc.result.outcome
            return StepResult(outcome, exc.result.detail)
        if status in (200, 204):
            return StepResult(Outcome.OK, "password set through Microsoft Graph")
        why = f"{says}"
        if status == 403:
            why += (
                " The application needs User-PasswordProfile.ReadWrite.All and the role User "
                "Administrator (for administrators a higher one)"
            )
        detail = f"Microsoft Graph did not set the password of {account.username} ({status}). {why}"
        return StepResult(Outcome.REJECTED_BY_DEVICE, detail[:400])

    async def change(
        self,
        session: GraphSession,
        account: AccountRef,
        current: str | None,
        new: str,
        ctx: DriverContext,
    ) -> StepResult:
        return await self.reconcile(session, account, new, ctx)

    async def persist(self, session: GraphSession, ctx: DriverContext) -> StepResult:
        return StepResult(Outcome.OK, "not needed")
