"""FIPS 140-3: only approved algorithms, done by OpenSSL's validated module.

The image built with ``--build-arg FIPS=1`` carries the module, allows OpenSSL nothing else and
sets WARDX_FIPS_MODE (docs/phase1/FIPS.md). What does not go through OpenSSL is chosen here.
"""

from __future__ import annotations

import _hashlib

from cryptography.hazmat.bindings._rust import openssl

from src.core.config import get_settings

# asyncssh's names. X25519, ChaCha20 and everything with SHA-1 are not among them.
_KEX = [
    "mlkem1024nistp384-sha384",
    "mlkem768nistp256-sha256",
    "ecdh-sha2-nistp521",
    "ecdh-sha2-nistp384",
    "ecdh-sha2-nistp256",
    "diffie-hellman-group16-sha512",
    "diffie-hellman-group18-sha512",
    "diffie-hellman-group14-sha256",
]
_CIPHERS = [
    "aes256-gcm@openssh.com",
    "aes128-gcm@openssh.com",
    "aes256-ctr",
    "aes192-ctr",
    "aes128-ctr",
]
_MACS = [
    "hmac-sha2-256-etm@openssh.com",
    "hmac-sha2-512-etm@openssh.com",
    "hmac-sha2-256",
    "hmac-sha2-512",
]


def enabled() -> bool:
    return get_settings().fips_mode


def module_active() -> bool:
    """Whether both ways to OpenSSL, Python's own and cryptography's, end in the module."""
    return openssl.is_fips_enabled() and _hashlib.get_fips_mode() == 1


def check() -> None:
    """At the start: the mode without the module would be a promise nobody keeps."""
    if enabled() and not module_active():
        raise RuntimeError(
            "WARDX_FIPS_MODE is on, but OpenSSL's FIPS module is not in use. Use the image built "
            "with FIPS=1 (docs/phase1/FIPS.md), or turn the mode off"
        )


def ssh_kex() -> dict[str, list[str]]:
    """For asyncssh, where only the key exchange can be chosen. Empty: its own defaults."""
    return {"kex_algs": _KEX} if enabled() else {}


def ssh_algorithms() -> dict[str, list[str]]:
    """For asyncssh's connections and servers. Empty: its own defaults."""
    if not enabled():
        return {}
    return {**ssh_kex(), "encryption_algs": _CIPHERS, "mac_algs": _MACS}
