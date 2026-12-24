"""Picking a person out of what an identity provider says about them."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class SsoError(Exception):
    """The sign-in cannot be accepted; the message is user-facing."""


def look(claims: Mapping[str, Any], name: str) -> Any:
    """A claim by its name; ``realm_access.roles`` also finds one inside another."""
    if not name:
        return None
    if name in claims:
        return claims[name]
    found: Any = claims
    for part in name.split("."):
        if not isinstance(found, Mapping) or part not in found:
            return None
        found = found[part]
    return found


def one(claims: Mapping[str, Any], name: str) -> str | None:
    value = look(claims, name)
    if isinstance(value, list | tuple):
        value = value[0] if value else None
    return str(value).strip() or None if isinstance(value, str | int) else None


def many(claims: Mapping[str, Any], name: str) -> tuple[str, ...]:
    value = look(claims, name)
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list | tuple):
        return ()
    return tuple(v.strip() for v in value if isinstance(v, str) and v.strip())
