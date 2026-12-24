"""What a terminal is asked for after the password."""

from __future__ import annotations

from dataclasses import replace

from sqlalchemy.ext.asyncio import AsyncSession

from src.contracts.dto.identity.second_step_dto import MoreDTO
from src.core.context import Actor
from src.dependencies.identity import build_mfa_service
from src.errors.exceptions import AppError, UnauthorizedError
from src.repositories.identity.user_repository import UserRepository
from src.services.identity.mfa_service import Proof


async def prompt(session: AsyncSession, actor: Actor) -> str | None:
    """None when nothing more is asked."""
    if actor.sign_in.mfa_proven:
        return None
    user = await UserRepository(session).get(actor.id)
    if user is None:
        raise UnauthorizedError("Session is no longer valid")
    methods, provider = await build_mfa_service(session).methods(user)
    if not methods:
        return None
    if "push" in methods:
        return f"{provider}: code, or Enter to be asked on your phone: "
    return f"{provider} code: " if provider else "Authenticator or recovery code: "


async def answer(
    session: AsyncSession, actor: Actor, said: str, state: str | None
) -> Actor | MoreDTO | None:
    """The actor when they passed, what is asked next, or None."""
    try:
        passed = await build_mfa_service(session).answer(
            actor.id,
            Proof(code=said) if said else Proof(push=True),
            source_ip=actor.source_ip,
            channel="ssh_gateway",
            state=state,
        )
    except AppError:
        return None
    return passed if isinstance(passed, MoreDTO) else replace(actor, sign_in=passed.sign_in)
