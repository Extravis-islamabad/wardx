"""The drive a remote desktop sees for file transfer: a folder of its own, gone afterwards.

guacd serves it to the target, so both containers mount the same place and run as the same
user. It belongs to one gateway: whatever is found there at start is left over.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import uuid
from pathlib import Path

import structlog

logger = structlog.get_logger(__name__)
_CHECK_SECONDS = 5


class FolderFull(Exception):
    pass


def _size(root: Path) -> int:
    total = 0
    for folder, _, files in os.walk(root):
        for name in files:
            try:
                total += os.lstat(os.path.join(folder, name)).st_size
            except OSError:
                continue  # removed meanwhile
    return total


class SharedFolder:
    def __init__(self, root: str, session_id: uuid.UUID) -> None:
        self.path = Path(root) / str(session_id)

    async def create(self) -> None:
        await asyncio.to_thread(self.path.mkdir, mode=0o700)

    async def watch(self, limit_bytes: int) -> None:
        """Raises once the target has filled it beyond the limit."""
        while True:
            await asyncio.sleep(_CHECK_SECONDS)
            if await asyncio.to_thread(_size, self.path) > limit_bytes:
                raise FolderFull

    async def remove(self) -> None:
        # guacd may still be finishing a write when the connection has just closed.
        for _ in range(5):
            await asyncio.to_thread(shutil.rmtree, self.path, ignore_errors=True)
            if not self.path.exists():
                return
            await asyncio.sleep(0.5)
        logger.error("desktop_files_left_behind", path=str(self.path))


def clear_leftovers(root: str) -> None:
    folder = Path(root)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    for left in folder.iterdir():
        if left.is_dir():
            shutil.rmtree(left, ignore_errors=True)
