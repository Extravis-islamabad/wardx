"""What a connected app's tokens reach: a few paths, whatever the person may do in the console.
A stolen extension token must not manage users or change policies."""

from __future__ import annotations

import re
from enum import StrEnum

_API = "/api/v1"
_ID = r"[0-9a-f-]{36}"


class AppKind(StrEnum):
    BROWSER = "browser"
    DESKTOP = "desktop"


_EVERY = [
    ("GET", "/auth/me"),
    ("DELETE", "/auth/apps/current"),
    ("GET", "/accounts"),
    ("GET", "/checkouts"),
    ("POST", "/checkouts"),
    ("POST", f"/checkouts/{_ID}/(reveal|checkin)"),
]
_ALLOWED: dict[str, list[tuple[str, str]]] = {
    AppKind.BROWSER: [
        ("GET", "/accounts/for-site"),
        ("POST", "/personal/accounts"),
        ("PATCH", f"/personal/accounts/{_ID}"),
    ],
    AppKind.DESKTOP: [
        ("GET", "/gateway/info"),
        ("GET", "/safes"),
        ("PUT", f"/accounts/{_ID}/star"),
        ("DELETE", f"/accounts/{_ID}/star"),
        ("POST", f"/accounts/{_ID}/open"),
        ("POST", f"/accounts/{_ID}/desktop/client"),
        ("POST", "/auth/gateway-password"),
    ],
}


def app_may(kind: str, method: str, path: str) -> bool:
    return any(
        method == m and re.fullmatch(_API + p, path) is not None
        for m, p in [*_EVERY, *_ALLOWED.get(kind, [])]
    )
