"""Drivers registered by platform id."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from src.core.enums import DEFAULT_PORTS, Platform, Protocol, SecretType
from src.rotation.drivers.base import Capability, Identity, PlatformDriver
from src.rotation.drivers.scripted import ScriptedDriver
from src.rotation.drivers.sited import SitedDriver

SNMP_NOT_ROTATABLE = (
    "SNMP credentials are stored and served to applications but not rotated yet; "
    "change them on the device and store the new value by hand"
)


class DriverRegistry:
    def __init__(self) -> None:
        self._drivers: dict[str, PlatformDriver] = {}

    def register(self, driver: PlatformDriver) -> None:
        self._drivers[str(driver.platform)] = driver

    def get(self, platform: str) -> PlatformDriver | None:
        driver = self._drivers.get(str(platform))
        if driver is not None and Protocol.API in getattr(driver, "protocols", ()):
            # Clouds are on the internet; a site there is where the computers it finds are.
            return driver
        return SitedDriver(driver) if driver else None

    def for_target(self, target) -> PlatformDriver | None:
        """The target's own driver: its platform's, or the changer written for it."""
        script = getattr(target, "changer", None)
        if script is not None and target.platform == Platform.GENERIC:
            return SitedDriver(ScriptedDriver(script))
        return self.get(target.platform)

    def for_account(self, target, secret_type: str, username: str = "") -> PlatformDriver | None:
        """The one that changes this account's secret: SSH keys have their own, and so have
        the people of an Entra ID tenant, next to its applications."""
        if target.platform == Platform.AZURE and "@" in username:
            from src.rotation.drivers.azure_users import AzureUserDriver

            return AzureUserDriver()
        if secret_type != SecretType.SSH_KEY:
            return self.for_target(target)
        if not keys_rotate_on(target):
            return None
        from src.rotation.drivers.linux_keys import LinuxKeyDriver

        return SitedDriver(LinuxKeyDriver())

    def platforms(self) -> frozenset[str]:
        return frozenset(self._drivers)

    @contextmanager
    def override(self, platform: str, driver: PlatformDriver) -> Iterator[None]:
        """Tests: swap in a driver for one platform, restoring the previous one after."""
        previous = self._drivers.get(str(platform))
        self._drivers[str(platform)] = driver
        try:
            yield
        finally:
            if previous is None:
                self._drivers.pop(str(platform), None)
            else:
                self._drivers[str(platform)] = previous


def keys_rotate_on(target) -> bool:
    return target.platform == Platform.LINUX and target.protocol == Protocol.SSH


def made_by_provider(target, secret_type: str, username: str) -> bool:
    """Whether the provider makes the account's new secret: no password policy applies."""
    driver = default_registry().for_account(target, secret_type, username)
    return Capability.ISSUED in getattr(driver, "capabilities", ())


def secret_refusal(secret_type: str, target) -> str | None:
    """Why PAMX does not change this kind of secret there."""
    if secret_type.startswith("snmp"):
        return SNMP_NOT_ROTATABLE
    if secret_type == SecretType.SSH_KEY:
        return None if keys_rotate_on(target) else "SSH keys are rotated on Linux and Unix only"
    if secret_type == SecretType.API_KEY and target.protocol == Protocol.API:
        return None
    return None if secret_type == SecretType.PASSWORD else "Only passwords and SSH keys are rotated"


_default: DriverRegistry | None = None


def default_registry() -> DriverRegistry:
    """The process-wide registry with every built-in driver."""
    global _default
    if _default is None:
        from src.rotation.drivers.active_directory import ActiveDirectoryDriver
        from src.rotation.drivers.aws import AwsDriver
        from src.rotation.drivers.azure import AzureAppDriver
        from src.rotation.drivers.cisco_ios import CiscoIosDriver
        from src.rotation.drivers.cisco_nxos import CiscoNxosDriver
        from src.rotation.drivers.fortinet_fortios import FortinetFortiosDriver
        from src.rotation.drivers.gcp import GcpDriver
        from src.rotation.drivers.h3c_comware import H3cComwareDriver
        from src.rotation.drivers.huawei_vrp import HuaweiVrpDriver
        from src.rotation.drivers.ibm_zos import IbmZosDriver
        from src.rotation.drivers.juniper_junos import JuniperJunosDriver
        from src.rotation.drivers.linux import LinuxDriver
        from src.rotation.drivers.mikrotik import MikroTikDriver
        from src.rotation.drivers.mssql import MssqlDriver
        from src.rotation.drivers.mysql import MysqlDriver
        from src.rotation.drivers.oracle import OracleDriver
        from src.rotation.drivers.paloalto_panos import PaloaltoPanosDriver
        from src.rotation.drivers.postgresql import PostgresqlDriver
        from src.rotation.drivers.sap import SapDriver
        from src.rotation.drivers.vmware_esxi import VmwareEsxiDriver
        from src.rotation.drivers.vmware_vcenter import VmwareVcenterDriver
        from src.rotation.drivers.windows import WindowsDriver

        _default = DriverRegistry()
        _default.register(LinuxDriver())
        _default.register(WindowsDriver())
        _default.register(MikroTikDriver())
        _default.register(CiscoIosDriver())
        _default.register(HuaweiVrpDriver())
        _default.register(CiscoNxosDriver())
        _default.register(FortinetFortiosDriver())
        _default.register(H3cComwareDriver())
        _default.register(JuniperJunosDriver())
        _default.register(PaloaltoPanosDriver())
        _default.register(PostgresqlDriver())
        _default.register(MssqlDriver())
        _default.register(MysqlDriver())
        _default.register(OracleDriver())
        _default.register(VmwareEsxiDriver())
        _default.register(VmwareVcenterDriver())
        _default.register(SapDriver())
        _default.register(IbmZosDriver())
        _default.register(ActiveDirectoryDriver())
        _default.register(AwsDriver())
        _default.register(GcpDriver())
        _default.register(AzureAppDriver())
    return _default


def identities_of(driver: PlatformDriver | None) -> frozenset[Identity]:
    """The device identities a driver needs pinned before it may rotate (SSH host key
    by default; MikroTik also its API-SSL certificate; databases and domain controllers only a TLS
    certificate)."""
    return frozenset(getattr(driver, "identities", (Identity.SSH,)))


def certificate_name(driver: PlatformDriver | None) -> str:
    """What to call the pinned certificate: MikroTik's belongs to its API-SSL service."""
    return "API-SSL certificate" if uses_api_ssl(driver) else "TLS certificate"


def uses_api_ssl(driver: PlatformDriver | None) -> bool:
    """Whether the driver uses a management API next to the target's own port."""
    return Identity.SSH in identities_of(driver) and Identity.TLS in identities_of(driver)


def uses_tls_identity(platform: str) -> bool:
    """Whether targets of this platform carry a TLS certificate pin."""
    return Identity.TLS in identities_of(default_registry().get(platform))


def ssh_port(target) -> int | None:
    """Where the target's SSH server listens, or None when PAMX uses none. The passwords of a
    Windows remote desktop target change over SSH, on ``api_port``."""
    if target.protocol == Protocol.SSH:
        return target.port
    if target.protocol == Protocol.RDP and target.platform == Platform.WINDOWS:
        return target.api_port or DEFAULT_PORTS[Protocol.SSH]
    return None
