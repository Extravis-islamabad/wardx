"""Stand-ins for the parts of AWS IAM, Google Cloud IAM and Microsoft Entra ID that make keys."""

from __future__ import annotations

import base64
import json
import re
import threading
import uuid
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from src.rotation.drivers import aws
from src.rotation.drivers.base import Credential

ROBOT = "deploy@isb-lab-1.iam.gserviceaccount.com"
APP, BOSS = str(uuid.UUID(int=0xA1)), str(uuid.UUID(int=0xB2))
PERSON = "sana@contoso.example"


class FakeKeys:
    def __init__(self) -> None:
        self.asked: list[str] = []
        self.broken: set[str] = set()  # calls that work, but whose answer is lost
        self.denied: set[str] = set()
        self.slow = 0  # how many times a new key is not known yet
        self.fresh = ""  # the key that was made last
        self.count = 0
        # AWS: key id -> (user, secret). Google: key id -> public key. Entra: app -> secrets.
        self.aws_keys: dict[str, tuple[str, str]] = {}
        self.google: dict[str, rsa.RSAPublicKey] = {}
        self.apps: dict[str, list[dict]] = {APP: [], BOSS: []}
        self.people = {PERSON: ""}
        self.signs_in = 0  # AADSTS number after a right password
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self) -> None:
                _, host, path = self.path.split("/", 2)
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                part = {"iam.amazonaws.com": fake.aws, "sts.amazonaws.com": fake.aws}.get(host)
                part = part or (fake.gcp if host.endswith("googleapis.com") else fake.entra)
                fake.lost = False
                status, said = part(self.command, host, "/" + path, self.headers, body)
                if fake.lost:
                    self.connection.close()
                    return
                self.send_response(status)
                self.send_header("Content-Length", str(len(said)))
                self.end_headers()
                self.wfile.write(said)

            do_GET = do_POST = do_DELETE = do_PATCH = answer

            def log_message(self, *args) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.handle_error = lambda *args: None
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def where(self, url: str) -> str:
        return f"http://127.0.0.1:{self.server.server_port}/{url.removeprefix('https://')}"

    def _note(self, call: str) -> bool:
        """Whether it is allowed; its answer may get lost."""
        self.asked.append(call)
        self.lost = call in self.broken
        return call not in self.denied

    def _not_yet(self) -> bool:
        self.slow -= self.slow > 0
        return self.slow > 0

    # ── AWS ──

    def add_aws(self, user: str) -> tuple[str, str]:
        self.count += 1
        key = (f"AKIAMADEUP{self.count:010d}", f"made-up/secret+{uuid.uuid4().hex}")
        self.aws_keys[key[0]] = (user, key[1])
        return key

    def aws(self, method, host, path, headers, body) -> tuple[int, bytes]:
        def no(code: str, status: int = 403) -> tuple[int, bytes]:
            error = f"<Error><Code>{code}</Code><Message>No.</Message></Error>"
            return status, f"<ErrorResponse>{error}</ErrorResponse>".encode()

        form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
        ident, service = re.search(
            r"Credential=(\w+)/\d+/[\w-]+/(\w+)/", headers["Authorization"]
        ).groups()
        user, secret = self.aws_keys.get(ident, ("", ""))
        if not user or (ident == self.fresh and self._not_yet()):
            return no("InvalidClientTokenId")
        wanted = aws.sign(
            "POST", host, "", body, Credential(ident, secret), region="us-east-1", service=service,
            now=datetime.strptime(headers["X-Amz-Date"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC),
        )  # fmt: skip
        if wanted["Authorization"] != headers["Authorization"]:
            return no("SignatureDoesNotMatch")
        action = form["Action"]
        if not self._note(action):
            return no("AccessDenied")
        whose = form.get("UserName", user)
        if whose != user and user != "boss":
            return no("AccessDenied")
        said = ""
        if action == "ListAccessKeys":
            rows = "".join(
                f"<member><AccessKeyId>{k}</AccessKeyId><Status>Active</Status></member>"
                for k, (u, _) in self.aws_keys.items()
                if u == whose
            )
            said = f"<AccessKeyMetadata>{rows}</AccessKeyMetadata>"
        elif action == "CreateAccessKey":
            key, value = self.add_aws(whose)
            self.fresh = key
            said = (
                f"<AccessKey><AccessKeyId>{key}</AccessKeyId>"
                f"<SecretAccessKey>{value}</SecretAccessKey></AccessKey>"
            )
        elif action in ("DeleteAccessKey", "GetAccessKeyLastUsed"):
            owner = self.aws_keys.get(form["AccessKeyId"], ("",))[0]
            if not owner or (action == "DeleteAccessKey" and owner != whose):
                return no("NoSuchEntity", 404)
            if action == "DeleteAccessKey":
                del self.aws_keys[form["AccessKeyId"]]
            said = f"<UserName>{owner}</UserName>"
        return 200, f"<R>{said}</R>".encode()

    # ── Google Cloud ──

    def add_google(self) -> str:
        self.count += 1
        key, ident = (
            rsa.generate_private_key(public_exponent=65537, key_size=2048),
            uuid.uuid4().hex,
        )
        self.google[ident] = key.public_key()
        pem = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()
        return json.dumps(
            {
                "project_id": "isb-lab-1",
                "private_key_id": ident,
                "private_key": pem,
                "client_email": ROBOT,
            }
        )

    def gcp(self, method, host, path, headers, body) -> tuple[int, bytes]:
        if host == "oauth2.googleapis.com":
            proof = parse_qs(body.decode())["assertion"][0]
            public = self.google.get(jwt.get_unverified_header(proof)["kid"])
            try:
                claims = jwt.decode(
                    proof, public, algorithms=["RS256"], options={"verify_aud": False}
                )
            except (jwt.PyJWTError, TypeError):
                return 400, b'{"error": "invalid_grant"}'
            may = "read" if claims["scope"].endswith("read-only") else "write"
            return 200, json.dumps({"access_token": f"token-{may}"}).encode()
        assert headers["Authorization"] == "Bearer token-write"
        base = f"/v1/projects/-/serviceAccounts/{ROBOT}/keys"
        assert path.startswith(base)
        if not self._note(method):
            return 403, b'{"error": {"message": "Permission denied"}}'
        if method == "POST":
            made = base64.b64encode(self.add_google().encode()).decode()
            return 200, json.dumps({"privateKeyData": made}).encode()
        found = self.google.pop(path.removeprefix(f"{base}/"), None)
        return (200, b"{}") if found else (404, b'{"error": {"message": "Not found"}}')

    # ── Microsoft Entra ID ──

    def add_entra(self, app: str, name: str = "by hand") -> str:
        self.count += 1
        secret = f"{self.count:03d}~{uuid.uuid4().hex}"
        self.apps[app].append(
            {"keyId": str(uuid.uuid4()), "hint": secret[:3], "displayName": name, "is": secret}
        )
        return secret

    def entra(self, method, host, path, headers, body) -> tuple[int, bytes]:
        if host == "login.microsoftonline.com":
            assert path == "/contoso.example/oauth2/v2.0/token"
            form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
            return self._token(form)
        assert host == "graph.microsoft.com"
        me = headers["Authorization"].removeprefix("Bearer app:")
        assert me in self.apps
        parts = urlsplit(unquote(path))
        call, sent = parts.path.removeprefix("/v1.0"), json.loads(body or b"{}")
        if not self._note(f"{method} {call.rpartition('/')[2]}"):
            return 403, b'{"error": {"message": "Insufficient privileges."}}'
        if method == "PATCH":
            who = call.removeprefix("/users/")
            assert sent["passwordProfile"]["forceChangePasswordNextSignIn"] is False
            self.people[who] = sent["passwordProfile"]["password"]
            return 204, b""
        if method == "GET" and not call.startswith("/applications("):
            return 200, json.dumps(self._listed(call, parts.query)).encode()
        app = re.match(r"/applications\(appId='([0-9a-f-]+)'\)", call)[1]
        if me not in (app, BOSS):
            return 403, b'{"error": {"message": "Insufficient privileges."}}'
        if method == "GET":
            shown = [{k: v for k, v in s.items() if k != "is"} for s in self.apps[app]]
            return 200, json.dumps({"appId": app, "passwordCredentials": shown}).encode()
        if call.endswith("/addPassword"):
            secret = self.fresh = self.add_entra(app, sent["passwordCredential"]["displayName"])
            return 200, json.dumps({"secretText": secret, "endDateTime": "2028-12-25T0"}).encode()
        before = len(self.apps[app])
        self.apps[app] = [s for s in self.apps[app] if s["keyId"] != sent["keyId"]]
        assert len(self.apps[app]) == before - 1
        return 204, b""

    def _token(self, form: dict) -> tuple[int, bytes]:
        def no(code: int) -> tuple[int, bytes]:
            said = {"error_codes": [code], "error_description": f"AADSTS{code}: No. Trace ID: x"}
            return 400, json.dumps(said).encode()

        secrets = [s["is"] for s in self.apps.get(form["client_id"], [])]
        if form["client_secret"] not in secrets:
            return no(7000215)
        if form["client_secret"] == self.fresh and self._not_yet():
            return no(7000215)
        if form["grant_type"] == "password":
            if self.people.get(form["username"]) != form["password"]:
                return no(50126)
            if self.signs_in:
                return no(self.signs_in)
        return 200, json.dumps({"access_token": f"app:{form['client_id']}"}).encode()

    @staticmethod
    def _listed(call: str, query: str) -> dict:
        if call == "/directoryRoles":
            return {
                "value": [
                    {"id": "r1", "displayName": "User Administrator"},
                    {"id": "r2", "displayName": "Directory Readers"},
                ]
            }
        if call.startswith("/directoryRoles/"):
            assert "r1" in call
            return {"value": [{"id": "u1"}, {"id": "sp", "appId": BOSS}]}
        if call == "/applications":
            return {"value": [{"appId": APP, "displayName": "Shop"}, {"appId": BOSS}]}
        ali = {"id": "u1", "userPrincipalName": "ali@contoso.example", "accountEnabled": True}
        if "skip" not in query:
            more = "https://graph.microsoft.com/v1.0/users?skip=1"
            return {"value": [ali], "@odata.nextLink": more}
        sana = {**ali, "id": "u2", "userPrincipalName": PERSON, "displayName": "Sana"}
        gone = {**ali, "id": "u3", "userPrincipalName": "old@contoso.example"}
        return {"value": [sana, {**gone, "accountEnabled": False}]}
