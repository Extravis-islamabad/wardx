"""What an extra lock is made of.

Key pairs are ML-KEM-1024 (FIPS 203), which a quantum computer does not break either; everything
else is AES-256-GCM. Something is sealed for a public key by agreeing on a new key with it, so
storing needs no password and opening needs the private half.

    lock password --argon2id (PBKDF2 in FIPS mode)--> key --> a person's private key
    a person's private key           --> a lock's private key
    a lock's private key             --> the credential's password
"""

from __future__ import annotations

import base64
import hashlib
import os

from argon2.low_level import Type, hash_secret_raw
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.mlkem import (
    MLKEM1024PrivateKey,
    MLKEM1024PublicKey,
)
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from src.core import fips
from src.vault.envelope import VaultIntegrityError, aead_open, aead_seal

# In front of what is sealed for a lock; nobody types a password that starts with a NUL.
MARK = "\x00pamx-extra-lock-1:"

_ENCAPSULATED = 1568
_NONCE = 12
_SALT = 16
# In front of what a password seals: how its key was made.
_ARGON2ID, _PBKDF2 = b"\x01", b"\x02"
_ROUNDS = 1_000_000
_INFO = b"pamx-extra-lock-1|"


def new_pair() -> tuple[bytes, bytes]:
    """(private, public)."""
    private = MLKEM1024PrivateKey.generate()
    return private.private_bytes_raw(), private.public_key().public_bytes_raw()


def _key(shared: bytes, aad: bytes) -> bytes:
    return HKDF(hashes.SHA256(), 32, None, _INFO + aad).derive(shared)


def seal_for(public: bytes, data: bytes, aad: bytes) -> bytes:
    shared, encapsulated = MLKEM1024PublicKey.from_public_bytes(public).encapsulate()
    nonce = os.urandom(_NONCE)
    return encapsulated + nonce + aead_seal(_key(shared, aad), nonce, data, encapsulated + aad)


def open_with(private: bytes, sealed: bytes, aad: bytes) -> bytes:
    encapsulated, rest = sealed[:_ENCAPSULATED], sealed[_ENCAPSULATED:]
    try:
        shared = MLKEM1024PrivateKey.from_seed_bytes(private).decapsulate(encapsulated)
    except ValueError as exc:
        raise VaultIntegrityError("what the lock holds is damaged") from exc
    return aead_open(_key(shared, aad), rest[:_NONCE], rest[_NONCE:], encapsulated + aad)


def _from_password(kind: bytes, password: str, salt: bytes) -> bytes:
    if kind == _PBKDF2:
        return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ROUNDS)
    return hash_secret_raw(
        password.encode(),
        salt,
        time_cost=3,
        memory_cost=64 * 1024,
        parallelism=4,
        hash_len=32,
        type=Type.ID,
    )


def seal_with_password(password: str, data: bytes, aad: bytes) -> bytes:
    """Slow on purpose; not for the event loop."""
    salt, nonce = os.urandom(_SALT), os.urandom(_NONCE)
    kind = _PBKDF2 if fips.enabled() else _ARGON2ID
    key = _from_password(kind, password, salt)
    return kind + salt + nonce + aead_seal(key, nonce, data, _INFO + aad)


def open_with_password(password: str, sealed: bytes, aad: bytes) -> bytes:
    """Raises VaultIntegrityError for a wrong password."""
    kind = sealed[:1]
    if kind not in (_ARGON2ID, _PBKDF2):
        raise VaultIntegrityError("what the lock password seals is damaged")
    salt, rest = sealed[1 : 1 + _SALT], sealed[1 + _SALT :]
    key = _from_password(kind, password, salt)
    return aead_open(key, rest[:_NONCE], rest[_NONCE:], _INFO + aad)


def lock_text(public: bytes, text: str, aad: bytes) -> str:
    return MARK + base64.b64encode(seal_for(public, text.encode(), aad)).decode()


def is_locked(text: str) -> bool:
    return text.startswith(MARK)


def unlock_text(private: bytes, text: str, aad: bytes) -> str:
    return open_with(private, base64.b64decode(text.removeprefix(MARK)), aad).decode()
