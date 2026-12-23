"""Policies that follow the folder tree: approval, rotation and application access.

A folder either has its own policies or takes all of them from the folder above. Inherited
values are copied into the folder, so whatever reads a policy needs no idea of the tree;
this keeps the copies in step. Stopping inheritance leaves the values as they are.

Named approvers are copied as they are. A folder with its own members may not hold them:
its health then says approvals are unreachable, and requests wait rather than pass.
"""

from __future__ import annotations

import uuid

from src.errors.exceptions import ConflictError
from src.repositories.safes.folder_repository import FolderRepository
from src.repositories.safes.policy_inheritance_repository import PolicyInheritanceRepository


class PolicyInheritance:
    def __init__(self, folders: FolderRepository, policies: PolicyInheritanceRepository) -> None:
        self._folders = folders
        self._policies = policies

    async def begin_change(self, folder_id: uuid.UUID) -> None:
        """Before saving a folder's policy: hold the tree still, and refuse a folder whose
        policies come from above."""
        await self._folders.lock_moves()
        if await self._policies.inherits(folder_id):
            raise ConflictError(
                "This folder takes its policies from the folder above; change them there, "
                "or stop inheriting first"
            )

    async def pass_down(self, folder_id: uuid.UUID) -> list[str]:
        """Copy the folder's policies to every folder that follows it. Returns their ids."""
        followers = await self._policies.followers(folder_id)
        await self._policies.copy(folder_id, followers)
        return [str(f) for f in followers]

    async def place(self, folder_id: uuid.UUID, parent_id: uuid.UUID | None, inherits: bool) -> int:
        """A folder arrived under ``parent_id``. Returns how many folders changed policy."""
        await self._policies.set_inherits(folder_id, inherits)
        if not inherits or parent_id is None:
            return 0
        changed = [folder_id, *await self._policies.followers(folder_id)]
        await self._policies.copy(parent_id, changed)
        return len(changed)
