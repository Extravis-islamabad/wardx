"""A remote desktop host's front door (negotiation and TLS) and a guacd that draws a little."""

from __future__ import annotations

import asyncio
import ssl
import threading

from src.gateway.guac import InstructionParser, encode
from tests.tls_support import TestCert, server_context

ARGS = (
    "VERSION_1_5_0",
    "hostname",
    "port",
    "timeout",
    "domain",
    "username",
    "password",
    "security",
    "ignore-cert",
    "cert-fingerprints",
    "disable-copy",
    "disable-paste",
    "disable-audio",
    "enable-font-smoothing",
    "resize-method",
    "client-name",
    "enable-drive",
    "drive-name",
    "drive-path",
    "disable-upload",
    "disable-download",
)
DRAWN = encode("size", 0, 1024, 768) + encode("img", 1, 14, 0, "image/png", 0, 0)
NLA, TLS, OLD = 2, 1, 0


class FakeRdpHost:
    """Presents a certificate the way Windows does. Runs in a thread: TLS in the middle of
    a stream is simplest with a plain socket."""

    def __init__(self, cert: TestCert, choice: int = NLA) -> None:
        import socket

        self.cert = cert
        self.choice = choice
        self.asked: list[bytes] = []
        self._socket = socket.create_server(("127.0.0.1", 0))
        self.port = self._socket.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                conn, _ = self._socket.accept()
            except OSError:
                return
            with conn:
                try:
                    conn.settimeout(3)
                    self.asked.append(conn.recv(64))
                    if self.choice == OLD:
                        conn.sendall(bytes.fromhex("0300000b06d00000123400"))
                        continue
                    conn.sendall(
                        bytes.fromhex("030000130ed000001234000200" + "0800")
                        + self.choice.to_bytes(4, "little")
                    )
                    with server_context(self.cert).wrap_socket(conn, server_side=True) as tls:
                        tls.recv(1)
                except (OSError, ssl.SSLError):
                    continue

    def close(self) -> None:
        self._socket.close()


class FakeGuacd:
    def __init__(self) -> None:
        self.connects: list[dict[str, str]] = []
        self.received: list[tuple[str, ...]] = []
        self.args = ARGS
        self.after_ready = DRAWN + encode("sync", 1000)
        self.hang_up = False
        self.writer: asyncio.StreamWriter | None = None
        self.port = 0
        self._server: asyncio.Server | None = None

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        self._server.close()

    async def send(self, text: str) -> None:
        self.writer.write(text.encode())
        await self.writer.drain()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        parser = InstructionParser()
        try:
            while data := await reader.read(65536):
                for got in parser.feed(data.decode()):
                    if got.opcode == "select":
                        writer.write(encode("args", *self.args).encode())
                    elif got.opcode == "connect":
                        self.connects.append(dict(zip(self.args, got.args, strict=True)))
                        writer.write((encode("ready", "$1") + self.after_ready).encode())
                        self.writer = writer
                        if self.hang_up:
                            return
                    elif self.connects:
                        self.received.append((got.opcode, *got.args))
        finally:
            writer.close()
