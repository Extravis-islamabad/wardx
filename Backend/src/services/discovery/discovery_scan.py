"""What a scan does on the wire: look over address ranges, or log in to one system with a
stored account and read its list of accounts. Nothing is ever changed on a system."""

from __future__ import annotations

from src.contracts.dto.discovery.discovery_dto import FoundDTO
from src.contracts.dto.rotation.rotation_dto import RotationTargetDTO
from src.core.enums import Platform, Protocol
from src.rotation.drivers.base import (
    Credential,
    DriverContext,
    FoundSystem,
    PlatformDriver,
    TargetRef,
    Transcript,
)
from src.rotation.drivers.registry import DriverRegistry
from src.services.rotation.rotation_engine import identity_refusal


def can_list_accounts(driver: PlatformDriver | None) -> bool:
    # A written password changer says so itself: only some have that part.
    return hasattr(driver, "list_accounts") and getattr(driver, "can_list", True)


def scan_refusal(target: RotationTargetDTO, registry: DriverRegistry) -> str | None:
    """Why PAMX must not log in there, checked before any connection."""
    driver = registry.for_target(target)
    if not can_list_accounts(driver):
        if target.changer:
            return f"The password changer of {target.name} does not say how to list accounts"
        return f"PAMX cannot list the accounts of a {target.platform} system"
    if target.protocol not in driver.protocols:
        return f"{target.name} is not reached over a protocol PAMX lists accounts with"
    if not target.is_active:
        return f"Target {target.name} is inactive"
    if target.protocol == Protocol.SSH and not target.ssh_host_key:
        return f"{target.name} has no pinned SSH host key; pin it first (Targets → Host key)"
    return identity_refusal(target, driver)


def _system(found: FoundSystem) -> FoundDTO:
    windows = found.windows
    if windows is None:
        windows = "windows" in (found.detail or "windows").lower()
    platform = Platform.WINDOWS if windows else Platform.LINUX
    protocol, port = (Protocol.RDP, 3389) if windows else (Protocol.SSH, 22)
    return FoundDTO(found.address, port, platform, protocol, detail=found.detail)


async def list_accounts(
    target: RotationTargetDTO,
    username: str,
    secret: str,
    enable_secret: str | None,
    registry: DriverRegistry,
    *,
    connect_timeout: float,
    command_timeout: float,
) -> list[FoundDTO]:
    """The system's accounts and, from a domain controller, its computers. DriverError."""
    driver = registry.for_target(target)
    ref = TargetRef(
        target.id,
        target.name,
        target.address,
        target.port,
        target.platform,
        target.protocol,
        target.ssh_host_key,
        pinned_tls_pem=target.tls_cert_pem,
        pinned_tls_fingerprint=target.tls_cert_fingerprint,
        api_port=target.api_port,
        site_id=target.site_id,
        database=target.database,
    )
    ctx = DriverContext(
        Transcript([secret, enable_secret or ""]),
        connect_timeout=connect_timeout,
        command_timeout=command_timeout,
    )
    session = await driver.connect(ref, Credential(username, secret, enable_secret), ctx)
    try:
        found = [
            FoundDTO(
                target.address,
                target.port,
                target.platform,
                target.protocol,
                account.username,
                account.privileged,
                account.detail,
            )
            for account in await driver.list_accounts(session, ctx)
        ]
        if hasattr(driver, "list_systems"):
            found += [_system(s) for s in await driver.list_systems(session, ctx)]
        return found
    finally:
        await session.close()
