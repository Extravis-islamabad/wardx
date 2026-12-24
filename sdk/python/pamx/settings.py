"""Where the address and the client secret come from.

The environment goes first. ``pamx init`` keeps the rest in the home folder: on Windows the
secret is encrypted for this user (DPAPI), elsewhere the file is readable by this user only.
"""

from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path
from typing import Any

from pamx.client import ConfigError

_KEYS = {
    "url": "PAMX_URL",
    "client_id": "PAMX_CLIENT_ID",
    "client_secret": "PAMX_CLIENT_SECRET",
    "ca_file": "PAMX_CA_FILE",
}


def path() -> Path:
    given = os.environ.get("PAMX_CONFIG")
    return Path(given) if given else Path.home() / ".pamx" / "config.json"


def _dpapi(data: bytes, *, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32  # type: ignore[attr-defined]
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    source = Blob(len(data), ctypes.create_string_buffer(data, len(data)))
    result = Blob()
    work = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if not work(ctypes.byref(source), None, None, None, None, 0x1, ctypes.byref(result)):
        raise ConfigError("Windows cannot open the saved client secret. Run: pamx init")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel32.LocalFree(result.data)


def save(url: str, client_id: str, client_secret: str, ca_file: str | None) -> Path:
    where = path()
    values: dict[str, Any] = {"url": url, "client_id": client_id}
    if ca_file:
        values["ca_file"] = os.path.abspath(ca_file)
    if sys.platform == "win32":
        sealed = _dpapi(client_secret.encode(), protect=True)
        values["client_secret_dpapi"] = base64.b64encode(sealed).decode()
    else:
        values["client_secret"] = client_secret
    where.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fresh = where.with_name(where.name + ".new")
    fresh.unlink(missing_ok=True)
    # Never readable by others, not even for a moment.
    with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        json.dump(values, file, indent=2)
    os.replace(fresh, where)
    return where


def load() -> dict[str, Any]:
    """The arguments of ``Client``."""
    saved: dict[str, Any] = {}
    where = path()
    # With everything in the environment, the file does not matter.
    if not all(os.environ.get(_KEYS[k]) for k in ("url", "client_id", "client_secret")):
        try:
            if os.name == "posix" and where.stat().st_mode & 0o077:
                raise ConfigError(f"Others can read {where}. Run: chmod 600 {where}")
            saved = json.loads(where.read_text())
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            raise ConfigError(f"{where} cannot be read") from exc
    if "client_secret_dpapi" in saved and not os.environ.get(_KEYS["client_secret"]):
        sealed = base64.b64decode(saved["client_secret_dpapi"])
        saved["client_secret"] = _dpapi(sealed, protect=False).decode()
    found = {key: os.environ.get(name) or saved.get(key) for key, name in _KEYS.items()}
    missing = [_KEYS[k] for k in ("url", "client_id", "client_secret") if not found[k]]
    if missing:
        raise ConfigError(f"Not set: {', '.join(missing)}. Set them, or run: pamx init")
    return found
