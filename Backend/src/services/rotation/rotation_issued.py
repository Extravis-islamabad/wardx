"""What is different when the provider makes the secret, as clouds do with keys (mixed into JobRun).

PAMX cannot store such a secret first and set it then. So the provider is asked for a second key
while the old one stays valid, and what it answers is stored before anything else happens. From
there on it goes as with SSH keys (rotation_keys.py): the new one has to work before the old one
is removed.
"""

from __future__ import annotations

import asyncio

import structlog

from src.contracts.dto.rotation.rotation_dto import DEVICE_CHANGED, RUNNING
from src.rotation.drivers.base import (
    AccountRef,
    Capability,
    DriverError,
    Issued,
    Outcome,
    StepResult,
)

logger = structlog.get_logger(__name__)

# A new key is not known everywhere at once: how often, and how many seconds apart, it is tried.
SETTLE_TRIES = 10
SETTLE_SECONDS = 3.0


class IssuedMixin:
    @property
    def issued(self) -> bool:
        return Capability.ISSUED in self.driver.capabilities

    def who(self, version: int | None) -> AccountRef:
        """The account with the user name that belongs to this version."""
        if version is not None and version == self.c and self.new_username:
            return AccountRef(self.account.id, self.new_username)
        return self.account

    async def settled(self, version: int) -> StepResult:
        result = await self.verify(version)
        for _ in range(SETTLE_TRIES if self.issued else 0):
            if result.outcome != Outcome.AUTH_FAILED:
                break
            await asyncio.sleep(SETTLE_SECONDS)
            result = await self.verify(version)
        return result

    async def issue(self) -> str | None:
        """Ask for the new key and store it. The old one stays as it is."""
        if self.job.change_sent_at is not None and not self.driver.asks_again:
            await self.unknown_key("PAMX stopped while it asked for a new key")
            return None
        login = await self.login(after_change=False)
        dctx = self.dctx()
        try:
            session = await self.driver.connect(self.target, login, dctx)
        except DriverError as exc:
            await self.on_connect_failure(exc.result, "connect")
            return None
        try:
            async with self.e.store() as st:
                if self.via_reconcile:
                    await st.audit_reconcile_account_use(self.ctx)
            async with self.e.store() as st:
                if not await st.mark_change_sent(self.ctx, None):
                    return None
            await self.checkpoint("change_sent")
            result, made = await self.driver.issue(session, self.account, dctx)
            if made is None:
                await self._not_issued(result)
                return None
            await self.checkpoint("device_answered")
            return await self._keep(session, result, made, dctx)
        finally:
            await session.close()

    async def _not_issued(self, result: StepResult) -> None:
        step = ("issue", result, None)
        if result.outcome == Outcome.UNREACHABLE:
            await self.retry(
                RUNNING, result.detail, step, on_exhausted=self.fail, change_sent_at=None
            )
        elif result.outcome == Outcome.AMBIGUOUS:
            await self.unknown_key(result.detail, step)
        else:
            await self.fail(result.detail, step)

    async def unknown_key(self, detail: str, step=None) -> None:
        who = f"{self.ctx.account.username}@{self.ctx.target.name}"
        more = (
            f"{detail}. The current key still works. There may be a new one that PAMX does not "
            "have: look at the account's keys there and delete it"
        )
        await self.fail(more, step, alert=("rotation.unknown_key", f"Rotation of {who}: {more}"))

    async def _keep(self, session, result: StepResult, made: Issued, dctx) -> str | None:
        try:
            async with self.e.store() as st:
                self.n, self.c = await st.store_candidate(
                    self.ctx,
                    made.secret,
                    str(self.driver.platform),
                    issued=True,
                    new_username=made.username,
                )
        except Exception as exc:  # noqa: BLE001 - whatever it was, nobody else has this key
            logger.warning("rotation_vault_write_failed", job_id=str(self.job.id))
            account = AccountRef(self.account.id, made.username or self.account.username)
            back = await self.driver.take_off(session, account, made.secret, None, dctx)
            detail = f"Storing the new key in the vault failed: {type(exc).__name__}"
            if back.ok:
                await self.fail(f"{detail}. It was removed again", ("issue", result, None))
            else:
                await self.unknown_key(f"{detail}, and so did removing it", ("issue", back, None))
            return None
        self.new_username = made.username
        self._secrets[self.c] = made.secret
        async with self.e.store() as st:
            await st.step(self.job.id, "issue", result, self.c)
        await self.checkpoint(DEVICE_CHANGED)
        return DEVICE_CHANGED
