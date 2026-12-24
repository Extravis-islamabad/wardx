"""What is different when the secret is an SSH key (mixed into JobRun).

A key changes in two steps, so nobody is ever locked out: the driver's change adds the new one
beside the old one. Here, in place of saving on the device, a login with the new key has to work
before the old one is removed. If the server does not take the new key, it is removed again and
the old one stays in use.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from src.contracts.dto.rotation.rotation_dto import DEVICE_CHANGED, PERSISTED
from src.rotation.drivers.base import Capability, DriverError, Outcome, StepResult
from src.rotation.passwords import wrong_password
from src.rotation.ssh_keys import new_key

if TYPE_CHECKING:
    from src.services.rotation.rotation_run import Step


class KeyMixin:
    @property
    def keys(self) -> bool:
        return Capability.SSH_KEY in self.driver.capabilities

    async def new_ssh_key(self) -> str:
        """Of the kind the account has now. RSA takes a second or more, so in a thread."""
        old = await self.secret(self.n) if self.n else None
        return await asyncio.to_thread(new_key, old)

    async def wrong_secret(self, known: list[str]) -> str:
        if self.issued:
            return await asyncio.to_thread(self.driver.wrong_secret, known[0])
        return new_key() if self.keys else wrong_password(self.policy())

    async def retire_old_key(self) -> str | None:
        check = await self.settled(self.c)
        step: Step = ("verify_new_key", check, self.c)
        if check.outcome == Outcome.AUTH_FAILED and self.issued:
            await self.retry(
                DEVICE_CHANGED, check.detail, step, on_exhausted=self._refused_for_good
            )
            return None
        if check.outcome == Outcome.AUTH_FAILED:
            async with self.e.store() as st:
                await st.step(self.job.id, *step)
            await self.take_back()
            return None
        if not check.ok:
            await self.retry(DEVICE_CHANGED, check.detail, step, on_exhausted=self.attention)
            return None
        if not self.n and not self.issued:
            return await self.advance(PERSISTED, step)
        async with self.e.store() as st:
            await st.step(self.job.id, *step)
        result = await self._take_off(self.n, keep=self.c, after_change=True)
        step = ("remove_old_key", result, self.n)
        if result.ok:
            return await self.advance(PERSISTED, step)
        await self.retry(
            DEVICE_CHANGED,
            f"The new key works, but the old one could not be removed: {result.detail}",
            step,
            on_exhausted=self.attention,
        )
        return None

    async def _refused_for_good(self, detail: str, step: Step | None) -> None:
        async with self.e.store() as st:
            await st.step(self.job.id, *step)
        await self.take_back()

    async def take_back(self) -> None:
        result = await self._take_off(self.c, keep=None, after_change=False)
        step = ("remove_new_key", result, self.c)
        if result.outcome == Outcome.AUTH_FAILED:
            await self.attention("Neither the new nor the current key works", step)
            return
        where = "provider" if self.issued else "server"
        detail = f"The {where} did not accept a login with the new key; "
        if result.ok:
            detail += "it was removed again and the current one stays"
        else:
            detail += f"the current one stays, but the new one is still listed: {result.detail}"
        await self.fail_abandon(detail, step)

    async def _take_off(self, gone: int, *, keep: int | None, after_change: bool) -> StepResult:
        login = await self.login(after_change=after_change)
        kept = await self.secret(keep) if keep else None
        value = await self.secret(gone) if gone else ""
        dctx = self.dctx()
        try:
            session = await self.driver.connect(self.target, login, dctx)
        except DriverError as exc:
            return exc.result
        try:
            return await self.driver.take_off(session, self.who(gone), value, kept, dctx)
        finally:
            await session.close()
