"""Answers the PAMX gateway: one connection is one browser session.

The gateway sends one line of JSON: where to go, the user name and password, and which hosts
may be reached. It gets a line back when the site is signed in and the screen can be shown.
Closing the connection ends the browser and removes everything it kept.

Like guacd, this is handed passwords in the clear and asks nobody who they are: it belongs on
a private network with the gateway and guacd only.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import signal
import traceback
from urllib.parse import urlsplit

from pamx_browser.cdp import CdpError
from pamx_browser.login import LoginRunner, SignIn, SiteUnreachable
from pamx_browser.proxy import SessionProxy
from pamx_browser.screen import Screen, ScreenFailed

PORT = 4823
MAX_SESSIONS = int(os.environ.get("PAMX_BROWSER_SESSIONS", "4"))
_REQUEST_SECONDS = 10
_REQUEST_BYTES = 256 * 1024


class Agent:
    def __init__(self) -> None:
        self._free = list(range(1, MAX_SESSIONS + 1))

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        async def say(**message) -> None:
            writer.write(json.dumps(message).encode() + b"\n")
            await writer.drain()

        slot = None
        try:
            async with asyncio.timeout(_REQUEST_SECONDS):
                line = await reader.readline()
            if not line:
                return  # a health check
            asked = json.loads(line)
            if not self._free:
                await say(state="failed", reason="too many web sessions are open; try again later")
                return
            slot = self._free.pop(0)
            work = asyncio.create_task(self._session(slot, asked, say))
            gone = asyncio.create_task(reader.read())
            await asyncio.wait({work, gone}, return_when=asyncio.FIRST_COMPLETED)
            for task in (work, gone):
                task.cancel()
            await asyncio.gather(work, gone, return_exceptions=True)
        except (OSError, TimeoutError, ValueError):
            pass
        finally:
            if slot is not None:
                self._free.append(slot)
            writer.close()

    async def _session(self, slot: int, asked: dict, say) -> None:
        site = urlsplit(asked["url"])
        target = (site.hostname or "", site.port or 443)
        proxy = SessionProxy(target, asked.get("hosts") or [], asked.get("via"))
        width, height = asked["size"]
        screen = Screen(slot, (width, height))
        try:
            port = await proxy.start()
            await screen.start()
            await screen.browse(port, asked.get("spki"))
            await screen.cdp.attach()
            how = SignIn(
                url=asked["url"],
                username=asked["username"],
                password=asked["password"],
                origin=f"https://{site.netloc}",
                selectors=asked.get("selectors") or {},
            )
            signed_in = await LoginRunner(screen.cdp, how).run()
            await screen.cdp.detach()
            await say(
                state="ready", port=screen.port, password=screen.password, signed_in=signed_in
            )
            await screen.over()
            await say(state="ended")
            await asyncio.sleep(1)
        except SiteUnreachable as exc:
            await say(state="failed", reason=f"the site did not open ({exc})")
        except (CdpError, ScreenFailed) as exc:
            print(f"session failed: {exc}")
            await say(state="failed", reason="the browser did not start")
        except OSError:
            pass
        except Exception:
            traceback.print_exc()
            with contextlib.suppress(OSError):
                await say(state="failed", reason="the browser service had an error")
        finally:
            proxy.stop()
            await asyncio.shield(screen.stop())


async def main() -> None:
    os.umask(0o077)
    server = await asyncio.start_server(Agent().handle, "0.0.0.0", PORT, limit=_REQUEST_BYTES)
    stop = asyncio.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(name, stop.set)
    print(f"browser service on {PORT}, up to {MAX_SESSIONS} sessions")
    await stop.wait()
    server.close()
