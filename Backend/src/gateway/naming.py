"""The SSH login name carries who is connecting and where to.

    ssh -p 2222 alice%root%core-sw-1@wardx      user alice, account root on target core-sw-1
    ssh -p 2222 alice%core-sw-1@wardx           the target's only account

    ssh -p 2222 acme/alice%root%core-sw-1@wardx  the same, in the company 'acme'

``%`` is used because ``@`` needs quoting in most SSH clients and ``:`` is
common in Windows account names.
"""

from __future__ import annotations

from dataclasses import dataclass

SEPARATOR = "%"
COMPANY_SEPARATOR = "/"


@dataclass(frozen=True)
class GatewayLogin:
    wardx_user: str
    account: str | None
    target: str

    def in_company(self) -> tuple[str, str] | None:
        """(company code, user) when the user name names a company."""
        code, separator, user = self.wardx_user.partition(COMPANY_SEPARATOR)
        return (code, user) if separator and code and user else None


def parse_login(name: str) -> GatewayLogin:
    parts = name.split(SEPARATOR)
    if any(not p.strip() for p in parts):
        raise ValueError("empty part in login name")
    if len(parts) == 3:
        return GatewayLogin(parts[0], parts[1], parts[2])
    if len(parts) == 2:
        return GatewayLogin(parts[0], None, parts[1])
    raise ValueError(f"expected user{SEPARATOR}account{SEPARATOR}target")
