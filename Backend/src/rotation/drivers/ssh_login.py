"""SSH logins for rotation drivers: pinned host key only, one credential attempt.

- The host key must equal the pin from the gateway's TOFU store; rotation never pins.
  With no pin, or a different key, the credential is never sent.
- A stored private key is used as one; anything else is a password.
- Exactly one password submission per login, whichever method the server offers
  (keyboard-interactive or password), so a wrong password counts as one failure
  against the device's lockout policy, never two.
"""

from __future__ import annotations

import asyncio

import asyncssh

from src.core.fips import ssh_algorithms, ssh_kex
from src.rotation.drivers.base import DriverError, Outcome, StepResult, TargetRef
from src.rotation.ssh_keys import is_private_key, read_key
from src.transport.ssh import host_key_algs


class _OneShotClient(asyncssh.SSHClient):
    def __init__(self, secret: str) -> None:
        self._secret = secret
        self.used = False
        self._offered = False

    def password_auth_requested(self) -> str | None:
        if self.used:
            return None
        self.used = True
        return self._secret

    def kbdint_auth_requested(self) -> str | None:
        # Offered once: Windows refuses it without asking anything, and would be asked again
        # until it hangs up.
        if self.used or self._offered:
            return None
        self._offered = True
        return ""

    def kbdint_challenge_received(self, name, instructions, lang, prompts):
        if not prompts:
            return []
        if self.used or len(prompts) != 1:
            return None
        self.used = True
        return [self._secret]


async def presented_fingerprint(host: str, port: int, timeout: float) -> str | None:  # noqa: ASYNC109
    """The SHA256 fingerprint of the host key a device presents, or None if unreadable.
    Opens a connection without authenticating: no credential is ever sent."""
    try:
        key = await asyncio.wait_for(asyncssh.get_server_host_key(host, port, **ssh_kex()), timeout)
    except (OSError, asyncssh.Error, TimeoutError):
        return None
    return key.get_fingerprint("sha256") if key else None


async def ssh_login(
    target: TargetRef,
    username: str,
    secret: str,
    *,
    timeout: float,  # noqa: ASYNC109 - applied to the whole login
) -> asyncssh.SSHClientConnection:
    """Log in, or raise DriverError with the outcome (never retries the credential)."""
    if not target.pinned_host_key:
        raise DriverError(
            StepResult(
                Outcome.HOST_KEY_MISMATCH,
                f"{target.name} has no pinned SSH host key; pin it before rotating. "
                "The credential was not sent.",
            )
        )
    trusted = asyncssh.import_public_key(target.pinned_host_key)
    if is_private_key(secret):
        try:
            proof = {"client_keys": [read_key(secret)], "preferred_auth": "publickey"}
        except ValueError as exc:
            raise DriverError(StepResult(Outcome.REFUSED, f"{username}: {exc}")) from exc
    else:
        proof = {
            "client_factory": lambda: _OneShotClient(secret),
            "client_keys": None,
            "preferred_auth": "keyboard-interactive,password",
        }
    try:
        return await asyncio.wait_for(
            asyncssh.connect(
                target.address,
                target.port,
                username=username,
                known_hosts=([trusted], [], []),
                server_host_key_algs=host_key_algs(trusted),
                password=None,
                **proof,
                agent_path=None,
                config=None,
                **ssh_algorithms(),
            ),
            timeout,
        )
    except asyncssh.HostKeyNotVerifiable as exc:
        presented = await presented_fingerprint(target.address, target.port, timeout)
        raise DriverError(
            StepResult(
                Outcome.HOST_KEY_MISMATCH,
                f"HOST KEY MISMATCH for {target.name}: it presented "
                f"{presented or 'an unknown key'}, not the pinned key. "
                "The credential was not sent.",
                presented_fingerprint=presented,
            )
        ) from exc
    except asyncssh.PermissionDenied as exc:
        raise DriverError(
            StepResult(Outcome.AUTH_FAILED, f"{target.name} refused the login for {username}")
        ) from exc
    except TimeoutError as exc:
        raise DriverError(
            StepResult(Outcome.UNREACHABLE, f"Timed out connecting to {target.name}")
        ) from exc
    except (OSError, asyncssh.Error) as exc:
        raise DriverError(
            StepResult(Outcome.UNREACHABLE, f"Could not connect to {target.name}: {exc}")
        ) from exc
