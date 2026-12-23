"""One session's processes: a screen (Xvnc), a window manager and Chromium."""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import os
import secrets
import shutil
import signal
import tempfile

from pamx_browser.cdp import Cdp

CHROMIUM = "/usr/lib/chromium/chromium"
_KILL_SECONDS = 3


class ScreenFailed(Exception):
    pass


class Screen:
    def __init__(self, slot: int, size: tuple[int, int]) -> None:
        self.port = 5900 + slot
        self.password = secrets.token_hex(4)  # VNC reads no more than eight characters
        self._display = f":{slot}"
        self._size = size
        self._home = tempfile.mkdtemp(prefix="pamx-")
        self._processes: list[asyncio.subprocess.Process] = []
        self.cdp: Cdp | None = None

    def _env(self) -> dict[str, str]:
        return {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": self._home,
            "DISPLAY": self._display,
            "LANG": "C.UTF-8",
            "XDG_CONFIG_HOME": f"{self._home}/config",
            "XDG_CACHE_HOME": f"{self._home}/cache",
        }

    async def _spawn(self, *command: str, **kwargs) -> asyncio.subprocess.Process:
        process = await asyncio.create_subprocess_exec(
            *command,
            env=self._env(),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            start_new_session=True,
            **kwargs,
        )
        self._processes.append(process)
        return process

    async def start(self) -> None:
        maker = await asyncio.create_subprocess_exec(
            "vncpasswd", "-f", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE
        )
        sealed, _ = await maker.communicate(self.password.encode() + b"\n")
        path = f"{self._home}/vnc"
        with open(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600), "wb") as file:
            file.write(sealed)
        width, height = self._size
        server = await self._spawn(
            "Xvnc", self._display,
            "-rfbport", str(self.port), "-SecurityTypes", "VncAuth", "-PasswordFile", path,
            "-geometry", f"{width}x{height}", "-depth", "24",
            "-NeverShared", "-DisconnectClients=0",
            "-AcceptCutText=0", "-SendCutText=0", "-SendPrimary=0", "-SetPrimary=0",
            "-nolisten", "tcp",
        )  # fmt: skip
        for _ in range(100):
            if server.returncode is not None:
                break
            with contextlib.suppress(OSError):
                _, writer = await asyncio.open_unix_connection(
                    f"/tmp/.X11-unix/X{self._display[1:]}"
                )
                writer.close()
                break
            await asyncio.sleep(0.05)
        if server.returncode is not None:
            raise ScreenFailed("the screen did not start")
        await self._spawn("matchbox-window-manager", "-use_titlebar", "no")

    async def browse(self, proxy_port: int, spki: str | None) -> None:
        width, height = self._size
        flags = [
            "--kiosk", "--no-first-run", "--no-default-browser-check", "--disable-gpu",
            "--password-store=basic", "--disable-sync", "--disable-background-networking",
            "--disable-component-update", "--disable-quic", "--disable-breakpad",
            "--disable-features=BackForwardCache,Translate,MediaRouter,OptimizationHints",
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
            f"--window-size={width},{height}", "--window-position=0,0",
            f"--user-data-dir={self._home}/profile",
            f"--proxy-server=http://127.0.0.1:{proxy_port}", "--proxy-bypass-list=<-loopback>",
            "--remote-debugging-pipe",
        ]  # fmt: skip
        if spki:
            flags.append(f"--ignore-certificate-errors-spki-list={spki}")

        # Chromium reads commands from descriptor 3 and answers on 4.
        near_read, far_write = os.pipe()
        far_read, near_write = os.pipe()
        high = [fcntl.fcntl(fd, fcntl.F_DUPFD_CLOEXEC, 20) for fd in (far_read, far_write)]
        os.close(far_read)
        os.close(far_write)

        def descriptors() -> None:
            os.dup2(high[0], 3)
            os.dup2(high[1], 4)

        try:
            await self._spawn(
                CHROMIUM, *flags, "about:blank", preexec_fn=descriptors, pass_fds=(3, 4)
            )
        finally:
            for fd in high:
                os.close(fd)
        self.cdp = Cdp(near_read, near_write)
        await self.cdp.start()

    async def over(self) -> None:
        """Returns when the browser or its screen has ended."""
        waits = [asyncio.create_task(p.wait()) for p in self._processes]
        try:
            await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for wait in waits:
                wait.cancel()

    async def stop(self) -> None:
        if self.cdp:
            self.cdp.close()
        for process in reversed(self._processes):
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
        for process in self._processes:
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(_KILL_SECONDS):
                    await process.wait()
        shutil.rmtree(self._home, ignore_errors=True)
        for path in (f"/tmp/.X{self._display[1:]}-lock", f"/tmp/.X11-unix/X{self._display[1:]}"):
            with contextlib.suppress(OSError):
                os.unlink(path)
