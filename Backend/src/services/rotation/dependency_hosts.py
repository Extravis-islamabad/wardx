"""Signing in to the Windows computers where an account's dependencies are."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from src.contracts.dto.rotation.dependency_dto import FoundUsesDTO
from src.contracts.dto.rotation.rotation_dto import RotationAccountDTO, RotationTargetDTO
from src.core.enums import Platform
from src.rotation.drivers.base import Credential, DriverContext, StepResult, Transcript
from src.rotation.drivers.registry import DriverRegistry
from src.rotation.drivers.windows import WindowsDriver
from src.services.rotation.rotation_engine import identity_refusal, target_ref


@dataclass(frozen=True)
class Runner:
    """The account something runs as, and the system the account itself is on."""

    account: RotationAccountDTO
    target: RotationTargetDTO


class DependencyHosts:
    def __init__(
        self, registry: DriverRegistry, *, connect_timeout: float, command_timeout: float
    ) -> None:
        self._registry = registry
        self._timeouts = {"connect_timeout": connect_timeout, "command_timeout": command_timeout}

    def refusal(self, host: RotationTargetDTO, via: RotationAccountDTO | None) -> str | None:
        """Why PAMX must not sign in there, checked before any connection."""
        driver = self._registry.get(host.platform)
        if host.platform != Platform.WINDOWS or host.protocol not in driver.protocols:
            return f"{host.name} is not a Windows computer reached over SSH or remote desktop"
        if not host.is_active:
            return f"Target {host.name} is inactive"
        if not host.rotation_allowed:
            return f"Rotation is not allowed on target {host.name}"
        if not host.ssh_host_key:
            return f"{host.name} has no pinned SSH host key; pin it first (Targets → Host key)"
        if via is None:
            return f"There is no administrator account to sign in to {host.name} with"
        if via.secret_type != "password" or not via.secret_version:
            return f"No password is stored for {via.username} on {host.name}"
        return identity_refusal(host, driver)

    @asynccontextmanager
    async def _signed_in(
        self, runner: Runner, host: RotationTargetDTO, login: Credential
    ) -> AsyncIterator[tuple[WindowsDriver, object, str | None, DriverContext]]:
        ctx = DriverContext(Transcript([login.secret]), **self._timeouts)
        domain = None
        if runner.target.platform == Platform.ACTIVE_DIRECTORY:
            directory = self._registry.get(Platform.ACTIVE_DIRECTORY)
            domain = await directory.domain_of(target_ref(runner.target), ctx)
        driver = self._registry.get(Platform.WINDOWS)
        session = await driver.connect(target_ref(host), login, ctx)
        try:
            yield driver, session, domain, ctx
        finally:
            await session.close()

    async def find(
        self, runner: Runner, host: RotationTargetDTO, login: Credential
    ) -> FoundUsesDTO:
        """What runs as the account there. DriverError."""
        async with self._signed_in(runner, host, login) as (driver, session, domain, ctx):
            return await driver.uses(session, runner.account.username, domain, ctx)

    async def update(
        self,
        runner: Runner,
        host: RotationTargetDTO,
        login: Credential,
        use: tuple[str, str],
        new: str,
        *,
        restart: bool,
        start: bool,
    ) -> tuple[StepResult, bool]:
        """See WindowsDriver.update_use. DriverError when it could not sign in."""
        async with self._signed_in(runner, host, login) as (driver, session, domain, ctx):
            return await driver.update_use(
                session,
                runner.account.username,
                domain,
                use,
                new,
                ctx,
                restart=restart,
                start=start,
            )
