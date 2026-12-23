"""What the database and Active Directory drivers share: a login only over TLS with the
pinned certificate.

Such a target has one identity, its TLS certificate, read and accepted by an administrator
like MikroTik's. Without TLS nothing is sent. The certificate is verified inside the
handshake, before the login; only when that fails is the certificate read once more, to
report which one the server presents now.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.core.enums import Protocol
from src.rotation.drivers.base import (
    Capability,
    Credential,
    DriverContext,
    DriverError,
    Identity,
    Outcome,
    StepResult,
    TargetRef,
)
from src.rotation.policy import PasswordPolicy, platform_default
from src.transport import db_tls
from src.transport.routeros_api import Unavailable, normalise_fingerprint

TLS = "tls"


@dataclass
class TlsSession:
    login: Credential
    conn: Any

    async def close(self) -> None:
        # A lost connection has nothing left to close.
        try:
            await self.conn.close()
        except Exception:  # noqa: BLE001, S110
            pass


class PinnedTlsDriver:
    platform: str
    protocols = frozenset({Protocol.DB})
    # How the server is asked for TLS; None when it speaks nothing else.
    preface: db_tls.Preface | None = None
    kept = "not needed: the database stores the change at once"
    identities = frozenset({Identity.TLS})
    capabilities = frozenset(
        {Capability.CHANGE_SELF, Capability.CHANGE_VIA_RECONCILE, Capability.VERIFY}
    )

    @property
    def default_policy(self) -> PasswordPolicy:
        return platform_default(self.platform)

    async def fetch_certificate(self, host: str, port: int, wait_seconds: float) -> tuple[str, str]:
        return await db_tls.fetch_certificate(type(self).preface, host, port, wait_seconds)

    @staticmethod
    def result(ctx: DriverContext, outcome: Outcome, detail: str) -> StepResult:
        return StepResult(
            outcome, ctx.transcript.redact(detail), ctx.transcript.take(), channel=TLS
        )

    @staticmethod
    def require_pin(target: TargetRef) -> None:
        if not (target.pinned_tls_pem and target.pinned_tls_fingerprint):
            raise DriverError(
                StepResult(
                    Outcome.REFUSED,
                    f"{target.name} has no pinned TLS certificate (Targets → Host key). "
                    "Nothing was sent.",
                )
            )

    async def certificate_refused(
        self, target: TargetRef, ctx: DriverContext, why: str
    ) -> DriverError:
        """The handshake failed against the pin: say which certificate the server has."""
        try:
            _, presented = await self.fetch_certificate(
                target.address, target.port, ctx.connect_timeout
            )
        except Unavailable:
            presented = None
        if presented and presented == normalise_fingerprint(target.pinned_tls_fingerprint):
            # The pinned certificate itself no longer verifies (e.g. it expired).
            detail = f"The pinned TLS certificate of {target.name} failed verification ({why})."
            return DriverError(
                StepResult(Outcome.REFUSED, f"{detail} Nothing was sent.", channel=TLS)
            )
        return DriverError(
            StepResult(
                Outcome.HOST_KEY_MISMATCH,
                f"CERTIFICATE MISMATCH for {target.name}: it presented "
                f"{presented or 'an unreadable certificate'}, not the pinned one. "
                "Nothing was sent.",
                presented_fingerprint=presented,
                identity=Identity.TLS,
                channel=TLS,
            )
        )

    def no_tls(self, target: TargetRef) -> DriverError:
        return DriverError(
            StepResult(
                Outcome.CHANNEL_UNAVAILABLE,
                f"{target.name} does not offer TLS; turn it on in the database server. "
                "Nothing was sent.",
                channel=TLS,
            )
        )

    async def persist(self, session: TlsSession, ctx: DriverContext) -> StepResult:
        return StepResult(Outcome.OK, self.kept)
