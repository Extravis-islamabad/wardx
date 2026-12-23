"""Chromium's DevTools protocol over a pipe: no port that another program could connect to."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
from collections.abc import Callable


class CdpError(Exception):
    pass


class Cdp:
    def __init__(self, read_fd: int, write_fd: int) -> None:
        self._read_fd, self._write_fd = read_fd, write_fd
        self._next = 0
        self._waiting: dict[int, asyncio.Future] = {}
        self._listeners: list[Callable[[str, dict], None]] = []
        self._task: asyncio.Task | None = None
        self._writer: asyncio.StreamWriter | None = None
        self.session: str | None = None

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        reader = asyncio.StreamReader(limit=64 * 1024 * 1024)
        await loop.connect_read_pipe(
            lambda: asyncio.StreamReaderProtocol(reader), os.fdopen(self._read_fd, "rb", 0)
        )
        transport, protocol = await loop.connect_write_pipe(
            asyncio.streams.FlowControlMixin, os.fdopen(self._write_fd, "wb", 0)
        )
        self._writer = asyncio.StreamWriter(transport, protocol, None, loop)
        self._task = asyncio.create_task(self._read(reader))

    def on_event(self, listener: Callable[[str, dict], None]) -> None:
        self._listeners.append(listener)

    async def _read(self, reader: asyncio.StreamReader) -> None:
        try:
            while True:
                message = json.loads((await reader.readuntil(b"\0"))[:-1])
                future = self._waiting.pop(message.get("id"), None)
                if future is not None and not future.done():
                    if "error" in message:
                        future.set_exception(CdpError(message["error"].get("message", "")))
                    else:
                        future.set_result(message.get("result", {}))
                elif "method" in message:
                    for listener in self._listeners:
                        listener(message["method"], message.get("params", {}))
        except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ValueError):
            pass
        finally:
            for future in self._waiting.values():
                if not future.done():
                    future.set_exception(CdpError("the browser is gone"))
            self._waiting.clear()

    async def call(self, method: str, wait_seconds: float = 20, **params) -> dict:
        if self._task is None or self._task.done():
            raise CdpError("the browser is gone")
        self._next += 1
        number = self._next
        message = {"id": number, "method": method, "params": params}
        if self.session and not method.startswith(("Target.", "Browser.")):
            message["sessionId"] = self.session
        future = asyncio.get_running_loop().create_future()
        self._waiting[number] = future
        try:
            self._writer.write(json.dumps(message).encode() + b"\0")
            async with asyncio.timeout(wait_seconds):
                await self._writer.drain()
                return await future
        except TimeoutError as exc:
            raise CdpError(f"{method} took too long") from exc
        except OSError as exc:
            raise CdpError("the browser is gone") from exc
        finally:
            self._waiting.pop(number, None)

    async def attach(self) -> None:
        """To the first page, once there is one."""
        for _ in range(100):
            pages = [
                t
                for t in (await self.call("Target.getTargets"))["targetInfos"]
                if t["type"] == "page"
            ]
            if pages:
                found = await self.call(
                    "Target.attachToTarget", targetId=pages[0]["targetId"], flatten=True
                )
                self.session = found["sessionId"]
                return
            await asyncio.sleep(0.1)
        raise CdpError("the browser opened no page")

    async def detach(self) -> None:
        if self.session:
            with contextlib.suppress(CdpError):
                await self.call("Target.detachFromTarget", sessionId=self.session)
            self.session = None

    def close(self) -> None:
        if self._task:
            self._task.cancel()
        if self._writer:
            self._writer.close()
