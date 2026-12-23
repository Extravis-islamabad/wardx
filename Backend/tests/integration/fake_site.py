"""A web site with the kinds of sign-in the web launcher meets."""

from __future__ import annotations

import base64
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from tests.tls_support import TestCert, server_context

_PAGE = (
    "<!doctype html><meta charset=utf-8><title>{t}</title>"
    "<body style='background:{c}'><h1>{t}</h1>{b}"
)
_NAME = "<input name=username>"
_WORD = "<input type=password name=password>"
_POST = "<form method=post action={a}>{f}<button>Go</button></form>"


class FakeSite:
    def __init__(self, cert: TestCert, username: str, password: str) -> None:
        self.signed_in: list[str] = []
        self.refused: list[str] = []
        self.seen: list[str] = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def _send(self, title: str, body: str = "", status: int = 200, **headers) -> None:
                color = "#0a0" if title == "Welcome" else "#fff"
                data = _PAGE.format(t=title, b=body, c=color).encode()
                self.send_response(status)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(data)))
                for name, value in headers.items():
                    self.send_header(name.replace("_", "-"), value)
                self.end_headers()
                self.wfile.write(data)

            def _check(self, way: str, name: str, word: str) -> bool:
                good = (name, word) == (username, password)
                (site.signed_in if good else site.refused).append(way)
                return good

            def do_GET(self) -> None:
                path = urlsplit(self.path).path
                site.seen.append(path)
                if path == "/steps":
                    self._send("Who", _POST.format(a="/steps", f=_NAME))
                elif path == "/basic":
                    given = self.headers.get("Authorization", "")
                    name, _, word = (
                        base64.b64decode(given.removeprefix("Basic ")).decode().partition(":")
                    )
                    if given and self._check("basic", name, word):
                        self._send("Welcome")
                    else:
                        self._send("No", status=401, WWW_Authenticate='Basic realm="x"')
                elif path == "/script":  # reads input events only, as many frameworks do
                    self._send(
                        "Script",
                        "<div><input id=u><input id=p type=password></div><script>"
                        "const v={};for(const i of ['u','p'])document.getElementById(i)"
                        ".addEventListener('input',e=>v[i]=e.target.value);"
                        "document.getElementById('p').addEventListener('keydown',e=>{if(e.key"
                        "==='Enter')fetch('/api',{method:'POST',body:new URLSearchParams({"
                        "username:v.u,password:v.p})}).then(r=>{if(r.ok)document.body.innerHTML"
                        "='<h1>Welcome</h1>'})})</script>",
                    )
                else:
                    self._send("Sign in", _POST.format(a="/login", f=_NAME + _WORD))

            def do_POST(self) -> None:
                size = int(self.headers["Content-Length"])
                form = {k: v[0] for k, v in parse_qs(self.rfile.read(size).decode()).items()}
                path = urlsplit(self.path).path
                if path == "/steps" and "password" not in form:
                    hidden = f"<input type=hidden name=username value='{form['username']}'>"
                    self._send("Password", _POST.format(a="/steps", f=hidden + _WORD))
                elif self._check(path, form.get("username", ""), form.get("password", "")):
                    self._send("Welcome")
                else:
                    self._send("Sign in", _POST.format(a="/login", f=_NAME + _WORD))

            def log_message(self, *_: object) -> None:
                pass

        class Server(ThreadingHTTPServer):
            def handle_error(self, *_: object) -> None:
                pass  # a browser that refuses the certificate

        self._server = Server(("0.0.0.0", 0), Handler)  # noqa: S104 - for containers
        self._server.socket = server_context(cert).wrap_socket(
            self._server.socket, server_side=True, do_handshake_on_connect=False
        )
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
