"""The key provider of a company's vault: data keys wrapped under the company's own key.

Same interface as the master-key provider (src/keys/provider.py), so the vault does not
know the difference. The company's vault key is itself wrapped by the master key and kept
in the main database, and every wrap is bound to the company's id: a secret copied into
another company's database cannot be opened there.

The default company still wraps its data keys with the master key directly, as before there
were several (Backend/TENANCY.md).
"""

from __future__ import annotations

import uuid

from src.core.enums import KeyPurpose
from src.keys.provider import KeyIntegrityError, KeyProviderError, WrappedKey
from src.services.keys.tenant_key_service import TenantKeyService
from src.vault.envelope import (
    VaultIntegrityError,
    new_data_key,
    unwrap_data_key,
    wrap_data_key,
)

_PREFIX = "tenant-vault-v"


class TenantVaultKeys:
    active_key_id = "tenant-vault"

    def __init__(self, keys: TenantKeyService, tenant_id: uuid.UUID) -> None:
        self._tenant_keys = keys
        self._bound = f"tenant:{tenant_id}|".encode()

    async def wrap(self, key: bytes, aad: bytes) -> WrappedKey:
        version, tenant_key = await self._tenant_keys.active(KeyPurpose.VAULT)
        nonce, blob = wrap_data_key(tenant_key, key, self._bound + aad)
        return WrappedKey(f"{_PREFIX}{version}", nonce, blob)

    async def unwrap(self, wrapped: WrappedKey, aad: bytes) -> bytes:
        version = wrapped.key_id.removeprefix(_PREFIX)
        if version == wrapped.key_id or not version.isdigit():
            raise KeyProviderError("This secret was not sealed for this company")
        tenant_key = await self._tenant_keys.version(KeyPurpose.VAULT, int(version))
        if tenant_key is None:
            raise KeyProviderError(f"The company's vault key {version} is missing")
        try:
            return unwrap_data_key(tenant_key, wrapped.nonce, wrapped.blob, self._bound + aad)
        except VaultIntegrityError as exc:
            raise KeyIntegrityError(str(exc)) from exc

    async def generate(self, aad: bytes) -> tuple[bytes, WrappedKey]:
        key = new_data_key()
        return key, await self.wrap(key, aad)

    async def health(self) -> str:
        await self._tenant_keys.active(KeyPurpose.VAULT)
        return "available"
