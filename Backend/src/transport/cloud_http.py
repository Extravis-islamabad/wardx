"""HTTPS calls to a cloud provider's own API, with the public certificate authorities.

Only the hosts the caller builds itself are called, redirects are not followed, and an answer
is read up to a limit.
"""

from __future__ import annotations

import asyncio
import ssl

import urllib3

_LIMIT = 32 * 1024 * 1024


class CloudUnreachable(Exception):
    """The provider could not be asked; the message is user-facing."""


def _where(url: str) -> str:
    """Tests lead this to a server of their own."""
    return url


def _call(
    method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float
) -> tuple[int, bytes]:
    with urllib3.PoolManager(ssl_context=ssl.create_default_context()) as pool:
        answer = pool.request(
            method,
            _where(url),
            headers=headers,
            body=body,
            timeout=urllib3.Timeout(connect=timeout, read=timeout),
            retries=False,
            redirect=False,
            preload_content=False,
        )
        try:
            data = answer.read(_LIMIT + 1, decode_content=True)
            if len(data) > _LIMIT:
                raise CloudUnreachable("the answer is too long")
            return answer.status, data
        finally:
            answer.release_conn()


async def call(
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None = None,
    *,
    timeout: float,  # noqa: ASYNC109
) -> tuple[int, bytes]:
    host = url.split("/")[2]
    try:
        return await asyncio.to_thread(_call, method, url, headers, body, timeout)
    except urllib3.exceptions.SSLError as exc:
        raise CloudUnreachable(f"the certificate of {host} is not trusted") from exc
    except urllib3.exceptions.HTTPError as exc:
        raise CloudUnreachable(f"{host} could not be reached ({type(exc).__name__})") from exc
