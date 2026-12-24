"""The folder tree: where a safe sits, and whose members apply to it.

Rules:
- A folder either inherits its parent's members or has its own; never a mix.
- ``safes.manage`` holders move folders. Moving, or switching inheritance on, can hand the
  mover access to the accounts inside. That is a self-grant, refused and audited like one
  (safe_service.py), unless the branch holds no accounts.
- Switching inheritance off starts the folder with a copy of the members it had, so nobody
  gains or loses access. Switching it on drops its own members (kept in the audit event).
- Policies (approval, rotation, application access) are inherited separately from members
  (policy_inheritance.py). Active or inactive stays each folder's own.
"""

from __future__ import annotations

import uuid
from dataclasses import replace

from src.contracts.dto.safes.folder_dto import FolderDTO
from src.core.context import Actor
from src.core.permissions import SAFES_MANAGE
from src.errors.exceptions import ConflictError, NotFoundError, SelfGrantForbidden
from src.repositories.safes.folder_repository import FolderRepository
from src.repositories.safes.safe_member_repository import SafeMemberRepository
from src.services.audit.audit_service import AuditService
from src.services.safes.policy_inheritance import PolicyInheritance
from src.services.safes.safe_access_service import SafeAccessService


class FolderService:
    def __init__(
        self,
        folders: FolderRepository,
        members: SafeMemberRepository,
        access: SafeAccessService,
        audit: AuditService,
        policies: PolicyInheritance,
    ) -> None:
        self._folders = folders
        self._members = members
        self._access = access
        self._audit = audit
        self._policies = policies

    async def tree(self, actor: Actor) -> list[FolderDTO]:
        """The folders the actor can list. One whose parent they cannot see appears at the
        root, without naming the hidden parent."""
        ids = None if actor.can(SAFES_MANAGE) else await self._access.listable_safe_ids(actor)
        rows = await self._folders.tree(ids)
        shown = {f.id for f in rows}
        return [f if f.parent_id in shown else replace(f, parent_id=None) for f in rows]

    async def move(
        self,
        actor: Actor,
        folder_id: uuid.UUID,
        *,
        parent_id: uuid.UUID | None,
        inherit_permissions: bool,
        inherit_policy: bool | None = None,
    ) -> None:
        await self._folders.lock_moves()
        branch = await self._folders.lock_subtree(folder_id)
        if not branch:
            raise NotFoundError("Folder not found")
        before = branch[0]
        if parent_id in {f.id for f in branch}:
            raise ConflictError("A folder cannot move into itself or a folder inside it")
        parent = await self._folders.get(parent_id) if parent_id else None
        if parent_id and parent is None:
            raise NotFoundError("Destination folder not found")
        if before.is_personal or (parent is not None and parent.is_personal):
            raise ConflictError("Personal folders cannot be moved, nor others into them")
        if inherit_permissions and parent is None:
            raise ConflictError("A top-level folder has no parent to inherit from")

        if inherit_policy and parent is None:
            raise ConflictError("A top-level folder has no parent to take policies from")
        if inherit_policy is None:
            inherit_policy = before.inherit_policy and parent is not None

        old_source = before.permission_source_id
        source = parent.permission_source_id if inherit_permissions else folder_id
        # Those sharing this folder's members follow it; the rest of the branch keeps its own.
        followers = [f.id for f in branch if f.permission_source_id == old_source]
        copied = not inherit_permissions and before.inherit_permissions
        if source != old_source and not copied:
            await self._refuse_self_grant(actor, folder_id, followers, old_source, source)

        members_before = None
        if copied:
            await self._folders.copy_members(old_source, folder_id, actor.id)
        elif inherit_permissions and not before.inherit_permissions:
            members_before = [m.audit_view() for m in await self._members.list_for_safe(folder_id)]
            await self._folders.clear_members(folder_id)
        await self._folders.set_location(
            folder_id,
            parent_id=parent_id,
            inherit_permissions=inherit_permissions,
            source_id=source,
        )
        await self._folders.set_source([i for i in followers if i != folder_id], source)

        policy_changes = await self._policies.place(folder_id, parent_id, inherit_policy)

        after = await self._folders.get(folder_id)
        details = {"before": before.location_view(), "after": after.location_view()}
        if policy_changes:
            details["folders_given_parent_policy"] = policy_changes
        if members_before is not None:
            details["members_dropped"] = members_before
        await self._audit.record(
            actor,
            "safe.move",
            object_type="safe",
            object_id=folder_id,
            safe_id=folder_id,
            details=details,
        )
        await self._folders.commit()

    async def _refuse_self_grant(
        self,
        actor: Actor,
        folder_id: uuid.UUID,
        followers: list[uuid.UUID],
        old_source: uuid.UUID,
        new_source: uuid.UUID,
    ) -> None:
        if not await self._folders.has_accounts(followers):
            return
        principals = await self._access.principals(actor)
        held = await self._members.permissions_for(principals, [old_source, new_source])
        gained = held.get(new_source, set()) - held.get(old_source, set())
        unverified = not principals.groups_verified and await self._folders.has_group_members(
            new_source
        )
        if not gained and not unverified:
            return
        await self._audit.record(
            actor,
            "safe.move",
            object_type="safe",
            object_id=folder_id,
            safe_id=folder_id,
            outcome="failure",
            details={
                "reason": "self_grant_forbidden",
                "permission_source_id": str(new_source),
                "would_gain": sorted(gained),
            },
        )
        await self._folders.commit()
        raise SelfGrantForbidden(
            "This would give you new access to the credentials in this folder; "
            "another administrator must do it"
        )
