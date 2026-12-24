"""SSH key pairs for rotation, and the lines of an ``authorized_keys`` file they live on."""

from __future__ import annotations

import re

import asyncssh

_MIN_RSA_BITS = 3072
_MAX_RSA_BITS = 4096


def is_private_key(secret: str) -> bool:
    return secret.lstrip().startswith("-----BEGIN ") and "PRIVATE KEY-----" in secret


def read_key(secret: str) -> asyncssh.SSHKey:
    """The stored private key; ValueError says why it cannot be used."""
    try:
        return asyncssh.import_private_key(secret)
    except (asyncssh.KeyEncryptionError, asyncssh.KeyImportError, ValueError) as exc:
        if "assphrase" in str(exc):
            raise ValueError(
                "the stored SSH key has a passphrase, which PAMX does not keep"
            ) from exc
        raise ValueError("the stored SSH key cannot be read") from exc


def new_key(like: str | None = None) -> str:
    """A new private key of the kind the account has now, as the server is known to take that:
    RSA stays RSA (3072 bits or more) and ECDSA keeps its curve. Everything else is Ed25519."""
    algorithm, options = "ssh-ed25519", {}
    if like:
        try:
            old = read_key(like)
        except ValueError:
            old = None
        kind = old.get_algorithm() if old else ""
        if kind == "ssh-rsa":
            bits = old.convert_to_public().pyca_key.key_size
            algorithm = kind
            options = {"key_size": min(max(bits, _MIN_RSA_BITS), _MAX_RSA_BITS)}
        elif kind.startswith("ecdsa-sha2-"):
            algorithm = kind
    return (
        asyncssh.generate_private_key(algorithm, comment="PAMX", **options)
        .export_private_key("openssh")
        .decode()
    )


def public_part(secret: str) -> tuple[bytes, bytes]:
    """(type, base64) of the key's public half, as in authorized_keys."""
    kind, blob = read_key(secret).export_public_key("openssh").split()[:2]
    return kind, blob


def _holds(line: bytes, blob: bytes) -> bool:
    return not line.lstrip().startswith(b"#") and blob in line.split()


def holds(content: bytes, blob: bytes) -> bool:
    return any(_holds(line, blob) for line in content.splitlines())


def with_key(content: bytes, new: tuple[bytes, bytes], old_blob: bytes | None) -> bytes:
    """The file with the new key added. It gets the options of the line it will replace
    (``from=``, ``command=`` and so on), so a restricted key stays restricted."""
    if holds(content, new[1]):
        return content
    line = b" ".join((*new, b"PAMX"))
    if old_blob:
        for had in content.splitlines():
            if _holds(had, old_blob):
                key = re.compile(rb"\S+[ \t]+" + re.escape(old_blob))
                line = key.sub(lambda _: b" ".join(new), had, count=1)
                break
    if content and not content.endswith(b"\n"):
        content += b"\n"
    return content + line + b"\n"


def without_key(content: bytes, blob: bytes) -> bytes:
    return b"".join(ln for ln in content.splitlines(keepends=True) if not _holds(ln, blob))
