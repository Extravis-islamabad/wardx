"""A domain controller small enough to test against: LDAP over TLS, enough of it to log in,
find an account and change ``unicodePwd``, answering with Active Directory's own codes."""

from __future__ import annotations

import contextlib
import re
import socket
import ssl
import threading

from tests.tls_support import TestCert, server_context

BASE = "DC=corp,DC=example"
READ_ONLY = "1.2.840.113556.1.4.1920"


def tlv(tag: int, *parts: bytes) -> bytes:
    body = b"".join(parts)
    n = len(body)
    size = bytes([n]) if n < 128 else b"\x82" + n.to_bytes(2, "big")
    return bytes([tag]) + size + body


def text(value: str) -> bytes:
    return tlv(4, value.encode())


def parse(data: bytes) -> list[tuple[int, bytes]]:
    out, at = [], 0
    while at < len(data):
        tag, n, at = data[at], data[at + 1], at + 2
        if n & 0x80:
            size = n & 0x7F
            n, at = int.from_bytes(data[at : at + size], "big"), at + size
        out.append((tag, data[at : at + n]))
        at += n
    return out


def done(tag: int, code: int = 0, message: str = "") -> bytes:
    return tlv(tag, tlv(10, bytes([code])), text(""), text(message))


def quoted(password: str) -> bytes:
    return f'"{password}"'.encode("utf-16-le")


class FakeAd:
    def __init__(self, cert: TestCert, users: dict[str, str], *, read_only: bool = False) -> None:
        self.cert = cert
        self.users = users
        self.read_only = read_only
        self.admins: set[str] = set()
        self.states: dict[str, str] = {}  # what a correct password still answers: "533", ...
        self.refuse_policy = False
        self.logins: list[str] = []
        self.computers: dict[str, str] = {}  # name -> operating system

    def start(self) -> FakeAd:
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port = self._listener.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()
        return self

    def stop(self) -> None:
        # Closing alone leaves the port open on Linux while a thread waits in accept().
        with contextlib.suppress(OSError):
            self._listener.shutdown(socket.SHUT_RDWR)
        self._listener.close()

    def _accept(self) -> None:
        while True:
            try:
                conn, _ = self._listener.accept()
            except OSError:
                return
            threading.Thread(target=self._client, args=(conn,), daemon=True).start()

    def _client(self, conn: socket.socket) -> None:
        conn.settimeout(20)
        try:
            with server_context(self.cert).wrap_socket(conn, server_side=True) as tls:
                self._talk(tls)
        except (OSError, ssl.SSLError):
            pass
        finally:
            conn.close()

    def _talk(self, tls: ssl.SSLSocket) -> None:
        who, data = "", b""
        while True:
            while not (whole := self._whole(data)):
                got = tls.recv(65536)
                if not got:
                    return
                data += got
            message, data = data[:whole], data[whole:]
            body = parse(message)[0][1]
            number, (op, request) = parse(body)[:2]
            if op == 0x42:  # unbind
                return
            if op == 0x60:
                who, answers = self._bind(parse(request))
            elif op == 0x63:
                answers = self._search(request)
            else:
                answers = [self._modify(who, parse(request))]
            for answer in answers:
                tls.sendall(tlv(0x30, tlv(*number), answer))

    @staticmethod
    def _whole(data: bytes) -> int:
        if len(data) < 2:
            return 0
        n, at = data[1], 2
        if n & 0x80:
            at += n & 0x7F
            n = int.from_bytes(data[2:at], "big")
        return at + n if len(data) >= at + n else 0

    def _bind(self, fields) -> tuple[str, list[bytes]]:
        name, password = fields[1][1].decode(), fields[2][1].decode()
        self.logins.append(name)
        sam = name.rsplit("\\", 1)[-1].split("@")[0]
        why = "52e" if self.users.get(sam) != password else self.states.get(sam)
        if why:
            error = f"80090308: LdapErr: DSID-0C090447, AcceptSecurityContext error, data {why}, v4"
            return "", [done(0x61, 49, error)]
        return sam, [done(0x61)]

    def _search(self, request: bytes) -> list[bytes]:
        def entry(dn: str, **attributes: list[str]) -> bytes:
            rows = [
                tlv(0x30, text(k), tlv(0x31, *(text(v) for v in vs)))
                for k, vs in attributes.items()
            ]
            return tlv(0x64, text(dn), tlv(0x30, *rows))

        if not parse(request)[0][1]:
            capabilities = [READ_ONLY] if self.read_only else ["1.2.840.113556.1.4.800"]
            root = entry("", defaultNamingContext=[BASE], supportedCapabilities=capabilities)
            return [root, done(0x65)]
        if b"operatingSystem" in request:
            rows = [
                entry(f"CN={n},{BASE}", dNSHostName=[n], operatingSystem=[system])
                for n, system in self.computers.items()
            ]
            return [*rows, done(0x65)]
        if b"adminCount" in request:
            rows = [
                entry(
                    f"CN={n},CN=Users,{BASE}",
                    sAMAccountName=[n],
                    **({"adminCount": ["1"]} if n in self.admins else {}),
                )
                for n in self.users
            ]
            return [*rows, done(0x65)]
        wanted = re.search(rb"sAMAccountName\x04(.)", request, re.S)
        found = []
        if wanted:
            at = wanted.end()
            sam = request[at : at + wanted.group(1)[0]].decode()
            if sam in self.users:
                off = "514" if self.states.get(sam) == "533" else "512"
                found = [entry(f"CN={sam},CN=Users,{BASE}", userAccountControl=[off])]
        return [*found, done(0x65)]

    def _modify(self, who: str, fields) -> bytes:
        sam = re.match(r"CN=([^,]+)", fields[0][1].decode()).group(1)
        changes = []
        for _, change in parse(fields[1][1]):
            (_, kind), (_, attribute) = parse(change)
            (_, name), (_, values) = parse(attribute)
            assert name == b"unicodePwd"
            changes.append((kind[0], parse(values)[0][1]))
        kinds = [k for k, _ in changes]
        if kinds == [1, 0]:  # delete the old, add the new: the account's own change
            if changes[0][1] != quoted(self.users[sam]):
                return done(0x67, 19, "00000056: AtrErr: DSID-03191083, #1: problem 1005")
        elif kinds != [2] or who not in self.admins:
            return done(0x67, 50, "00000005: SecErr: DSID-031A11CC, problem 4003")
        if self.refuse_policy:
            return done(0x67, 19, "0000052D: AtrErr: DSID-03191083, #1: problem 1005")
        self.users[sam] = changes[-1][1].decode("utf-16-le")[1:-1]
        return done(0x67)
