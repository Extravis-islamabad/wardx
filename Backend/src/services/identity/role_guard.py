"""Who may manage whom: nobody hands out, or takes over, more than they hold.

An administrator (``roles.manage``) manages everyone. Anyone else with ``users.manage``
may only assign roles, and touch people, within their own permissions. Otherwise resetting
an administrator's password would be a way to become one.
"""

from __future__ import annotations

from src.contracts.dto.identity.user_dto import UserDTO
from src.core.context import Actor
from src.core.permissions import ROLES_MANAGE
from src.errors.exceptions import ForbiddenError


def ensure_may_assign(actor: Actor, permissions: frozenset[str]) -> None:
    if not actor.can(ROLES_MANAGE) and not permissions <= actor.permissions:
        raise ForbiddenError("You cannot give someone a role with more permissions than your own")


def ensure_may_manage(actor: Actor, user: UserDTO, grants: frozenset[str] = frozenset()) -> None:
    if actor.can(ROLES_MANAGE):
        return
    if not (user.role_permissions | grants) <= actor.permissions:
        raise ForbiddenError("This person has more permissions than you; an administrator must")
