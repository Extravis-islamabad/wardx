"""A stand-in for a system with web services, over real TLS."""

from __future__ import annotations

import base64
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tests.tls_support import server_context


class HangUp(Exception):
    """The answer never comes."""


class FakeWeb:
    """``answer(method, path, headers, body)`` returns (status, headers, body)."""

    def __init__(self, cert) -> None:
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def _any(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                try:
                    status, headers, out = fake.answer(self.command, self.path, self.headers, body)
                except HangUp:
                    self.close_connection = True
                    self.connection.close()
                    return
                self.send_response(status)
                for name, value in headers:
                    self.send_header(name, value)
                if status != 204:
                    self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            do_GET = do_POST = do_PUT = do_DELETE = _any

            def log_message(self, *args) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.handle_error = lambda *args: None
        self.server.socket = server_context(cert).wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, method: str, path: str, headers, body: bytes):
        raise NotImplementedError

    @staticmethod
    def basic(headers) -> tuple[str, str]:
        kind, _, proof = (headers.get("Authorization") or "").partition(" ")
        if kind != "Basic":
            return "", ""
        name, _, password = base64.b64decode(proof).decode().partition(":")
        return name, password

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
