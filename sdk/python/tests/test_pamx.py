"""The client and the command against a small PAMX on this machine. Standard library only."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from pamx import Client, ConfigError, Refused, Unreachable
from pamx import client as client_module
from pamx.cli import main

SECRET = "wxs_test-1"  # gitleaks:allow


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        s = self.server
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        path = self.path.replace("/api/v1/provider", "")
        s.calls.append(path)
        if s.first:
            return self.answer(*s.first.pop(0))
        if path == "/token":
            if body != {"client_id": "wxa_1", "client_secret": SECRET}:
                return self.no(401, "invalid_client")
            s.token += 1
            return self.ok({"access_token": f"t{s.token}", "expires_in": 300})
        if self.headers["Authorization"] != f"Bearer t{s.token}" or s.revoked:
            s.revoked = False
            return self.no(401, "invalid_token")
        if path == "/credentials/fetch" and body["target"] != {"name": "db-01"}:
            return self.no(404, "credential_not_found")
        s.bodies.append(body)
        self.ok(
            {
                "account_id": "a1",
                "target": {"id": "t", "name": "db-01", "address": "10.0.0.5", "external_ref": None},
                "kind": "ssh",
                "username": body.get("username", "root"),
                "secret": {"password": s.password},
                "version_id": "cv_1",
                "max_cache_seconds": s.cache,
            }
        )

    def ok(self, data):
        self.answer(200, {"success": True, "data": data})

    def no(self, status, code):
        self.answer(status, {"success": False, "error": {"code": code, "message": "No"}})

    def answer(self, status, body, headers=()):
        raw = json.dumps(body).encode()
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class Base(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        s = self.server
        s.calls, s.bodies, s.first = [], [], []
        s.token, s.revoked, s.cache, s.password = 0, False, 300, "p w\u00fc1"
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.url = f"http://127.0.0.1:{s.server_port}"
        sleeping = mock.patch.object(client_module.time, "sleep")
        self.slept = sleeping.start()
        self.addCleanup(sleeping.stop)

    def client(self, **kw):
        return Client(self.url, "wxa_1", kw.pop("secret", SECRET), **kw)


class ClientTest(Base):
    def test_kept_in_memory_until_asked_afresh(self):
        c = self.client()
        found = c.get("db-01", username="app")
        self.assertEqual((found.username, found.password), ("app", self.server.password))
        self.server.password = "new"
        self.assertNotEqual(c.get("DB-01", username="app").password, "new")
        self.assertEqual(c.get("db-01", username="app", fresh=True).password, "new")
        self.assertEqual(self.server.calls.count("/token"), 1)
        self.assertNotIn("new", repr(found) + repr(c) + repr(c.get("db-01", username="app")))
        self.assertNotIn(SECRET, repr(c))

    def test_nothing_is_kept_when_the_folder_says_so(self):
        self.server.cache = 0
        c = self.client()
        c.get("db-01")
        c.get("db-01")
        self.assertEqual(self.server.calls.count("/credentials/fetch"), 2)

    def test_a_revoked_token_is_replaced_once(self):
        c = self.client()
        c.get("db-01")
        self.server.revoked = True
        c.get_account("a1")
        self.assertEqual(self.server.calls.count("/token"), 2)

    def test_refusals_are_not_repeated_and_outages_are(self):
        c = self.client()
        with self.assertRaises(Refused) as caught:
            c.get("other")
        self.assertEqual(caught.exception.code, "credential_not_found")
        self.assertEqual(self.server.calls.count("/credentials/fetch"), 1)
        self.server.first = [
            (503, "down"),
            (429, {"error": {"code": "rate_limited", "message": "x"}}),
        ]
        c.get("db-01")
        self.server.first = [(503, "down")] * 3
        with self.assertRaises(Refused):
            c.get("db-01", fresh=True)

    def test_a_redirect_is_not_followed(self):
        self.server.first = [(307, {}, [("Location", self.url + "/api/v1/provider/token")])]
        with self.assertRaises(Unreachable):
            self.client().check()
        self.assertEqual(len(self.server.calls), 1)

    def test_only_https(self):
        for url in ("http://pamx.example.com", "pamx.example.com", "ftp://localhost", ""):
            with self.assertRaises(ConfigError):
                Client(url, "a", "b")

    def test_nobody_there(self):
        with self.assertRaises(Unreachable):
            Client("http://127.0.0.1:1", "a", "b", timeout=1).check()


class CommandTest(Base):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.config = Path(folder.name) / "home" / "config.json"
        clean = {k: v for k, v in os.environ.items() if not k.startswith("PAMX_")}
        env = mock.patch.dict(os.environ, {**clean, "PAMX_CONFIG": str(self.config)}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def run_cli(self, *args, stdin=""):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with mock.patch.object(sys, "stdin", io.StringIO(stdin)):
                code = main(args)
        return code, out.getvalue(), err.getvalue()

    def init(self, secret=SECRET):
        return self.run_cli(
            "init", "--url", self.url, "--client-id", "wxa_1", "--secret-stdin", stdin=secret + "\n"
        )

    def test_init_then_get(self):
        self.assertEqual(self.run_cli("get", "db-01")[0], 5)
        self.assertEqual(self.init("wrong")[0], 1)
        self.assertFalse(self.config.exists())
        self.assertEqual(self.init()[0], 0)
        if os.name == "posix":
            self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)
        else:
            self.assertNotIn(SECRET, self.config.read_text())
        self.assertEqual(self.run_cli("get", "db-01")[1], self.server.password + "\n")
        self.assertEqual(self.run_cli("get", "db-01", "-u", "app", "-f", "username")[1], "app\n")
        shown = json.loads(self.run_cli("get", "db-01", "--json")[1])
        self.assertEqual(shown["secret"], {"password": self.server.password})
        code, out, err = self.run_cli("get", "nothing")
        self.assertEqual((code, out), (3, ""))
        self.assertIn("credential_not_found", err)

    @unittest.skipUnless(os.name == "posix", "POSIX file rights")
    def test_a_file_others_can_read_is_refused(self):
        self.init()
        self.config.chmod(0o644)
        self.assertEqual(self.run_cli("check")[0], 5)

    def test_run_gives_the_program_its_passwords_and_nothing_else(self):
        script = (
            "import os, sys; e = os.environ; "
            "print(ascii(e['DB']), e['U'], 'PAMX_CLIENT_SECRET' in e); sys.exit(7)"
        )
        env = {
            **os.environ,
            "PAMX_URL": self.url,
            "PAMX_CLIENT_ID": "wxa_1",
            "PAMX_CLIENT_SECRET": SECRET,
        }
        done = subprocess.run(
            [sys.executable, "-m", "pamx", "run", "-e", "DB=db-01/app"]
            + ["-e", "U=db-01/app#username", "--", sys.executable, "-c", script],
            env=env,
            capture_output=True,
            text=True,
            cwd=Path(__file__).resolve().parents[1],
        )
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertEqual(done.stdout.strip(), f"{ascii(self.server.password)} app False")

    def test_run_says_what_is_wrong(self):
        self.init()
        for args in (["-e", "DB"], ["-e", "1X=db-01"], ["-e", "DB="], ["-e", "DB=db-01"]):
            self.assertEqual(self.run_cli("run", *args, "--")[0], 5)


SHELLS = [found for name in ("powershell", "pwsh") if (found := shutil.which(name))]
MODULE = Path(__file__).resolve().parents[2] / "powershell" / "Pamx" / "Pamx.psd1"
SCRIPT = """
$ErrorActionPreference = 'Stop'
Import-Module '{module}'
Connect-Pamx
$one = Get-PamxCredential db-01 -UserName app
$two = Get-PamxCredential db-01 -UserName app
$null = Get-PamxCredential -AccountId 5d0a7c52-1c0b-4a8e-9d53-7a6f0d6b2e41
$code = try {{ Get-PamxCredential other }} catch {{ $_.Exception.Data['PamxCode'] }}
$password = $one.Credential.GetNetworkCredential().Password
$same = $password -ceq ('p w' + [char]0xFC + '1') -and $two.Secret.password -ceq $password
$text = ($one | Format-List | Out-String) + ($one | Format-Table | Out-String)
$hidden = -not $text.Contains($password)
$plain = try {{ Connect-Pamx -Url http://pamx.example.com; 'taken' }} catch {{ 'refused' }}
"$($one.Credential.UserName) $same $hidden $code $plain"
"""


class PowerShellTest(Base):
    def test_the_module(self):
        for shell in SHELLS:
            with self.subTest(shell=shell):
                self.server.calls.clear()
                env = {
                    **os.environ,
                    "PAMX_URL": self.url,
                    "PAMX_CLIENT_ID": "wxa_1",
                    "PAMX_CLIENT_SECRET": SECRET,
                }
                policy = ["-ExecutionPolicy", "Bypass"] if os.name == "nt" else []
                done = subprocess.run(
                    [shell, "-NoProfile", "-NonInteractive", *policy, "-Command", "-"],
                    input=SCRIPT.format(module=MODULE),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=90,
                )
                self.assertIn(
                    "app True True credential_not_found refused", done.stdout, done.stderr
                )
                self.assertEqual(self.server.calls.count("/token"), 1)
                self.assertEqual(self.server.calls.count("/credentials/fetch"), 2)


if __name__ == "__main__":
    unittest.main()
