"""A small SQL Server: its login protocol inside TLS, and the few statements PAMX sends."""

from __future__ import annotations

import contextlib
import re
import socket
import ssl
import struct
import threading

from src.transport.tds_tls import hello, packet
from tests.tls_support import server_context

_WHO = re.compile(r"ALTER LOGIN \[(.+?)\] WITH PASSWORD = N'(.*?)'(?: OLD_PASSWORD = N'(.*?)')?$")


def _text(value: str) -> bytes:
    return value.encode("utf-16-le")


def _done(status: int = 0) -> bytes:
    return b"\xfd" + struct.pack("<HHQ", status, 0, 0)


def _error(number: int, message: str) -> bytes:
    body = struct.pack("<IBB", number, 1, 14) + struct.pack("<H", len(message)) + _text(message)
    body += b"\x00\x00" + struct.pack("<I", 1)
    return b"\xaa" + struct.pack("<H", len(body)) + body + _done(2)


def _rows(*rows: tuple[str, ...]) -> bytes:
    out = b"\x81" + struct.pack("<H", len(rows[0]) if rows else 1)
    for i in range(len(rows[0]) if rows else 1):
        out += struct.pack("<IHBH5sB", 0, 1, 0xE7, 512, b"\x09\x04\xd0\x00\x34", 2) + _text(f"c{i}")
    for row in rows:
        out += b"\xd1" + b"".join(struct.pack("<H", len(v) * 2) + _text(v) for v in row)
    return out + _done(0x10)


class FakeMssql:
    def __init__(self, cert=None, users: dict[str, str] | None = None) -> None:
        self.context = server_context(cert) if cert else None
        self.users = users or {}
        self.windows: set[str] = set()
        self.admins = {"sa"}
        self.says: dict[str, tuple[int, str]] = {}  # name → what a right password gets
        self.refuses: tuple[int, str] | None = None
        self.drops: str | None = None  # hang up "before" or "after" taking the change
        self.logins: list[str] = []
        self.statements: list[str] = []

    async def __aenter__(self) -> FakeMssql:
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port = self._listener.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()
        return self

    async def __aexit__(self, *_) -> None:
        with contextlib.suppress(OSError):
            self._listener.shutdown(socket.SHUT_RDWR)
        self._listener.close()

    def _accept(self) -> None:
        while True:
            try:
                conn, _ = self._listener.accept()
            except OSError:
                return
            conn.settimeout(5)
            with contextlib.suppress(OSError, EOFError), conn:
                self._serve(conn)

    # ── The wire ──

    def _exactly(self, n: int) -> bytes:
        while len(self.plain) < n:
            try:
                got = self.tls.read(65536) if self.secure else self.conn.recv(65536)
            except ssl.SSLWantReadError:
                self._pump()
                continue
            if not got:
                raise EOFError
            self.plain += got
        out, self.plain = self.plain[:n], self.plain[n:]
        return out

    def _pump(self) -> None:
        data = self.conn.recv(65536)
        if not data:
            raise EOFError
        self.incoming.write(data)

    def _packet(self) -> bytes:
        body, status = b"", 0
        while not status & 1:
            _, status, length = struct.unpack(">BBH4x", self._exactly(8))
            body += self._exactly(length - 8)
        return body

    def _send(self, body: bytes, kind: int = 4) -> None:
        if not self.secure:
            self.conn.sendall(packet(kind, body))
            return
        self.tls.write(packet(kind, body))
        self.conn.sendall(self.outgoing.read())

    def _serve(self, conn: socket.socket) -> None:
        self.conn, self.plain, self.secure = conn, b"", False
        self._packet()
        self._send(hello(1 if self.context else 2))
        if self.context is None:
            return
        self.incoming, self.outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
        self.tls = self.context.wrap_bio(self.incoming, self.outgoing, server_side=True)
        while True:
            self.incoming.write(self._packet())
            try:
                self.tls.do_handshake()
            except ssl.SSLWantReadError:
                self._send(self.outgoing.read(), 0x12)
                continue
            self._send(self.outgoing.read(), 0x12)
            break
        self.secure = True
        me = self._login(self._packet())
        while me:
            body = self._packet()
            sql = body[struct.unpack_from("<I", body)[0] :].decode("utf-16-le")
            answer = self._run(me, sql)
            if answer is None:
                return
            self._send(answer)

    # ── What it knows ──

    def _login(self, body: bytes) -> str | None:
        def field(at: int) -> bytes:
            start, length = struct.unpack_from("<HH", body, at)
            return body[start : start + length * 2]

        name = field(40).decode("utf-16-le")
        hidden = (b ^ 0xA5 for b in field(44))
        password = bytes((b << 4 | b >> 4) & 0xFF for b in hidden).decode("utf-16-le")
        self.logins.append(name)
        if self.users.get(name) != password:
            self._send(_error(18456, f"Login failed for user '{name}'."))
            return None
        if name in self.says:
            self._send(_error(*self.says[name]))
            return None
        program = "Microsoft SQL Server"
        ack = b"\x01\x74\x00\x00\x04" + bytes([len(program)]) + _text(program) + b"\x10\x00\x00\x00"
        self._send(b"\xad" + struct.pack("<H", len(ack)) + ack + _done())
        return name

    def _run(self, me: str, sql: str) -> bytes | None:
        self.statements.append(sql)
        if "sys.server_principals" in sql:
            name = re.search(r"name = N'(.*)'$", sql)[1].replace("''", "'")
            if name in self.windows:
                return _rows(("U",))
            return _rows(*([("S",)] if name in self.users and self._sees(me, name) else []))
        if "sys.sql_logins" in sql:
            return _rows(*((n, "1" if n in self.admins else "0") for n in sorted(self.users)))
        if m := _WHO.match(sql):
            name, new, old = (x and x.replace("''", "'").replace("]]", "]") for x in m.groups())
            if self.drops == "before":
                return None
            if old is None and me not in self.admins:
                return _error(15151, f"Cannot alter the login '{name}'")
            if self.refuses or (old is not None and old != self.users[name]):
                return _error(*(self.refuses or (15151, "Cannot alter the login")))
            self.users[name] = new
            return None if self.drops == "after" else _done()
        return _done()

    def _sees(self, me: str, name: str) -> bool:
        return me == name or me in self.admins
