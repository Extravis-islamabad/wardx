"""Files kept with an account: certificates, licences, configurations (docs/phase1/FILES.md).

- Whoever may list the account sees their names; adding and deleting needs ``manage_accounts``.
- The content is sealed in the vault like a password and leaves it like one: only to the holder of
  an active check-out who may see the secret (CheckoutService.read_file).
- Every change is audited with the name, size and SHA-256, never the content.
"""

from __future__ import annotations

import base64
import hashlib
import unicodedata
import uuid

from src.contracts.dto.inventory.account_dto import AccountDTO
from src.contracts.dto.inventory.account_file_dto import AccountFileDTO
from src.core.context import Actor
from src.core.enums import SafePermission
from src.core.permissions import INVENTORY_MANAGE
from src.errors.exceptions import AppError, ConflictError, ForbiddenError, NotFoundError
from src.repositories.inventory.account_file_repository import AccountFileRepository
from src.services.audit.audit_service import AuditService
from src.services.inventory.account_fields import ACCOUNT_FILE
from src.services.inventory.account_service import AccountService
from src.services.vault.vault_service import VaultService

MAX_BYTES = 10 * 1024 * 1024
MAX_FILES = 20
_MAX_NAME = 200


class InvalidFile(AppError):
    status_code = 422
    code = "invalid_file"


def clean_name(name: str) -> str:
    """Only the last part of a path, without characters that hide or change what is shown."""
    last = name.replace("\\", "/").rpartition("/")[2]
    kept = "".join(c for c in last if unicodedata.category(c)[0] != "C").strip().strip(".")
    if not kept or len(kept) > _MAX_NAME:
        raise InvalidFile(f"Give the file a name of 1 to {_MAX_NAME} characters")
    return kept


class AccountFileService:
    def __init__(
        self,
        files: AccountFileRepository,
        accounts: AccountService,
        vault: VaultService,
        audit: AuditService,
    ) -> None:
        self._files = files
        self._accounts = accounts
        self._vault = vault
        self._audit = audit

    async def list(self, actor: Actor, account_id: uuid.UUID) -> list[AccountFileDTO]:
        account = await self._accounts.get_visible(actor, account_id)
        return await self._files.of_account(account.id)

    async def of_account(self, account: AccountDTO) -> list[AccountFileDTO]:
        """Only for a caller that may reveal the account's secret."""
        return await self._files.of_account(account.id)

    async def _manageable(self, actor: Actor, account_id: uuid.UUID) -> AccountDTO:
        account = await self._accounts.get(account_id, lock=True)
        await self._accounts.authorise(actor, account, SafePermission.MANAGE_ACCOUNTS)
        if not account.target.personal and not actor.can(INVENTORY_MANAGE):
            raise ForbiddenError("You may not manage credentials")
        return account

    async def add(
        self, actor: Actor, account_id: uuid.UUID, name: str, content: bytes
    ) -> AccountFileDTO:
        account = await self._manageable(actor, account_id)
        if account.extra_lock:
            raise ConflictError("The extra lock covers the password only, not files")
        name = clean_name(name)
        if not content:
            raise InvalidFile("The file is empty")
        if len(content) > MAX_BYTES:
            raise InvalidFile(f"A file has at most {MAX_BYTES // 1024 // 1024} MB")
        there = await self._files.of_account(account.id)
        if len(there) >= MAX_FILES:
            raise ConflictError(f"A credential keeps at most {MAX_FILES} files")
        if any(f.name.lower() == name.lower() for f in there):
            raise ConflictError(f"There is a file called {name} already; delete it first")
        digest = hashlib.sha256(content).hexdigest()
        file_id = await self._files.add(
            {
                "account_id": account.id,
                "name": name,
                "size": len(content),
                "sha256": digest,
                "uploaded_by": actor.id,
            }
        )
        await self._vault.store(
            owner_type=ACCOUNT_FILE,
            owner_id=file_id,
            version=1,
            plaintext=base64.b64encode(content).decode(),
            created_by=actor.id,
        )
        await self._record(actor, "account.file_add", account, file_id, name, len(content), digest)
        await self._files.commit()
        return await self._files.get(account.id, file_id)

    async def delete(self, actor: Actor, account_id: uuid.UUID, file_id: uuid.UUID) -> None:
        account = await self._manageable(actor, account_id)
        found = await self._get(account, file_id)
        await self._vault.shred(ACCOUNT_FILE, [found.id])
        await self._files.delete(found.id)
        await self._record(
            actor, "account.file_delete", account, found.id, found.name, found.size, found.sha256
        )
        await self._files.commit()

    async def read(self, account: AccountDTO, file_id: uuid.UUID) -> tuple[AccountFileDTO, bytes]:
        """Only for a caller that may reveal the account's secret, and audits it."""
        found = await self._get(account, file_id)
        text = await self._vault.read(owner_type=ACCOUNT_FILE, owner_id=found.id, version=1)
        return found, base64.b64decode(text)

    async def _get(self, account: AccountDTO, file_id: uuid.UUID) -> AccountFileDTO:
        found = await self._files.get(account.id, file_id)
        if found is None:
            raise NotFoundError("File not found")
        return found

    async def _record(
        self,
        actor: Actor,
        action: str,
        account: AccountDTO,
        file_id: uuid.UUID,
        name: str,
        size: int,
        digest: str,
    ) -> None:
        await self._audit.record(
            actor,
            action,
            object_type="account",
            object_id=account.id,
            safe_id=account.safe_id,
            details={"file_id": str(file_id), "name": name, "size": size, "sha256": digest},
        )
