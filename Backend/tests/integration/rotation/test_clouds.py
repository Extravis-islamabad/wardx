"""Discovery in AWS and Google Cloud, against stand-ins that check every signature and speak
over real HTTP. None of this proves the real clouds answer the same."""

from __future__ import annotations

import json
import re
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from src.rotation.drivers import aws
from src.rotation.drivers.base import Credential
from src.transport import cloud_http
from tests.integration.rotation.rotation_support import tag
from tests.integration.rotation.test_discovery import console  # noqa: F401

KEY_ID = "AKIDEXAMPLE000000000"
KEY_SECRET = "made-up/secret+for-tests"  # gitleaks:allow
NS = 'xmlns="https://example.com/doc/"'


class FakeCloud:
    """Answers by host; ``denied`` names actions or paths the login may not use."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []
        self.denied: set[str] = set()
        self.secret = KEY_SECRET
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cloud = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self) -> None:
                _, host, path = self.path.split("/", 2)
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                how = cloud.aws if "amazonaws" in host else cloud.gcp
                status, said = how(host, "/" + path, self.headers, body)
                self.send_response(status)
                self.send_header("Content-Length", str(len(said)))
                self.end_headers()
                self.wfile.write(said)

            do_GET = do_POST = answer

            def log_message(self, *args) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def where(self, url: str) -> str:
        return f"http://127.0.0.1:{self.server.server_port}/{url.removeprefix('https://')}"

    # ── AWS ──

    def aws(self, host, path, headers, body) -> tuple[int, bytes]:
        form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
        action = form["Action"]
        self.asked.append((host, action))
        service, region = (
            re.search(r"/\d{8}/([\w-]+)/(\w+)/aws4", headers["Authorization"])[2],
            (re.search(r"/\d{8}/([\w-]+)/", headers["Authorization"])[1]),
        )
        wanted = aws.sign(
            "POST",
            host,
            "",
            body,
            Credential(KEY_ID, self.secret),
            region=region,
            service=service,
            now=datetime.strptime(headers["X-Amz-Date"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC),
        )
        if wanted["Authorization"] != headers["Authorization"]:
            return 403, self._error("SignatureDoesNotMatch", "The signature does not match.")
        if action in self.denied or (action, region) in self.denied:
            return 403, self._error("AccessDenied", f"not authorized to perform {action}")
        return 200, getattr(self, f"_{action}")(form, region).encode()

    @staticmethod
    def _error(code: str, message: str) -> bytes:
        inside = f"<Error><Code>{code}</Code><Message>{message}</Message></Error>"
        return f"<ErrorResponse {NS}>{inside}</ErrorResponse>".encode()

    def _GetCallerIdentity(self, form, region) -> str:
        return f"<R {NS}><Account>123456789012</Account></R>"

    def _GetAccountAuthorizationDetails(self, form, region) -> str:
        assert (form["Filter.member.1"], form["Filter.member.2"]) == ("User", "Group")

        def policy(name: str) -> str:
            held = f"<member><PolicyName>{name}</PolicyName></member>"
            return f"<AttachedManagedPolicies>{held}</AttachedManagedPolicies>"

        if "Marker" not in form:
            inside = (
                "<UserDetailList>"
                f"<member><UserName>root-like</UserName>{policy('AdministratorAccess')}</member>"
                "<member><UserName>ali</UserName><GroupList><member>admins</member></GroupList>"
                "</member></UserDetailList><IsTruncated>true</IsTruncated><Marker>two</Marker>"
            )
        else:
            inside = (
                "<UserDetailList><member><UserName>reader</UserName>"
                f"{policy('ReadOnlyAccess')}</member></UserDetailList>"
                f"<GroupDetailList><member><GroupName>admins</GroupName>{policy('IAMFullAccess')}"
                "</member></GroupDetailList><IsTruncated>false</IsTruncated>"
            )
        return f"<R {NS}><Result>{inside}</Result></R>"

    def _DescribeRegions(self, form, region) -> str:
        names = "".join(
            f"<item><regionName>{r}</regionName></item>" for r in ("eu-west-1", "me-south-1")
        )
        return f"<R {NS}><regionInfo>{names}</regionInfo></R>"

    def _DescribeInstances(self, form, region) -> str:
        def box(ident: str, ip: str, extra: str = "", state: str = "running") -> str:
            return (
                "<item><instancesSet><item>"
                f"<instanceId>{ident}</instanceId><privateIpAddress>{ip}</privateIpAddress>"
                f"<instanceState><name>{state}</name></instanceState>{extra}"
                "</item></instancesSet></item>"
            )

        name = "<tagSet><item><key>Name</key><value>windows-proxy</value></item></tagSet>"
        if region == "me-south-1":
            boxes = box("i-3", "10.2.0.3", "<platform>windows</platform>")
        elif "NextToken" not in form:
            boxes = box("i-1", "10.1.0.1", name) + "</reservationSet><nextToken>n2</nextToken>"
            return f"<R {NS}><reservationSet>{boxes}</R>"
        else:
            boxes = box("i-2", "10.1.0.2") + box("i-9", "10.1.0.9", state="terminated")
        return f"<R {NS}><reservationSet>{boxes}</reservationSet></R>"

    # ── Google Cloud ──

    def key_file(self) -> str:
        pem = self.key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()
        return json.dumps(
            {
                "type": "service_account",
                "project_id": "isb-lab-1",
                "private_key_id": "k1",
                "private_key": pem,
                "client_email": "pamx@isb-lab-1.iam.gserviceaccount.com",
                # Never used: the key must not go to an address from a file.
                "token_uri": "https://elsewhere.example/token",
            },
            indent=2,
        )

    def gcp(self, host, path, headers, body) -> tuple[int, bytes]:
        parts = urlsplit(path)
        self.asked.append((host, parts.path))
        if host == "oauth2.googleapis.com":
            proof = parse_qs(body.decode())["assertion"][0]
            try:
                claims = jwt.decode(
                    proof,
                    self.key.public_key(),
                    algorithms=["RS256"],
                    audience="https://oauth2.googleapis.com/token",
                )
            except jwt.PyJWTError:
                return 400, b'{"error": "invalid_grant"}'
            assert claims["scope"].endswith("cloud-platform.read-only")
            return 200, b'{"access_token": "token-1", "expires_in": 3599}'
        assert headers["Authorization"] == "Bearer token-1"
        if host in self.denied:
            return 403, b'{"error": {"message": "Permission denied on the project"}}'
        return 200, json.dumps(self._gcp(host, parts)).encode()

    def _gcp(self, host, parts) -> dict:
        assert "/projects/isb-lab-1" in parts.path
        if host == "cloudresourcemanager.googleapis.com":
            robot = "serviceAccount:deploy@isb-lab-1.iam.gserviceaccount.com"
            return {
                "bindings": [
                    {"role": "roles/owner", "members": ["user:ali@corp.example"]},
                    {"role": "roles/editor", "members": [robot, "group:devs@corp.example"]},
                    {"role": "roles/viewer", "members": ["user:sana@corp.example"]},
                ]
            }
        if host == "iam.googleapis.com":
            if "pageToken=p2" not in parts.query:
                mine = {"email": "pamx@isb-lab-1.iam.gserviceaccount.com"}
                return {"accounts": [mine], "nextPageToken": "p2"}
            old = {"email": "old@isb-lab-1.iam.gserviceaccount.com", "disabled": True}
            return {"accounts": [{"email": "deploy@isb-lab-1.iam.gserviceaccount.com"}, old]}
        windows = "https://www.googleapis.com/compute/v1/projects/windows-cloud/licenses/w2022"

        def box(name: str, ip: str, licenses: list[str]) -> dict:
            return {
                "name": name,
                "zone": "https://x/zones/me-central1-a",
                "networkInterfaces": [{"networkIP": ip}],
                "disks": [{"licenses": licenses}],
            }

        boxes = [box("web", "10.9.0.2", []), box("ad", "10.9.0.3", [windows])]
        return {"items": {"zones/me-central1-a": {"instances": boxes}, "zones/x": {}}}


@pytest.fixture
def cloud(monkeypatch):
    fake = FakeCloud()
    monkeypatch.setattr(cloud_http, "_where", fake.where)
    yield fake
    fake.server.shutdown()


async def _source(client, admin, console, platform, address, username, secret):  # noqa: F811
    body = {"name": f"{platform}-{tag()}", "address": address, "platform": platform}
    made = await client.post("/targets", headers=admin, json={**body, "protocol": "api"})
    assert made.status_code == 201, made.text
    target = made.json()["data"]
    assert target["non_rotatable_reason"].startswith("read only")
    body = {"target_id": target["id"], "username": username, "secret": secret}
    made = await client.post("/accounts", headers=admin, json={**body, "secret_type": "api_key"})
    assert made.status_code == 201, made.text
    return await console.source(account_id=made.json()["data"]["id"])


async def test_aws_users_and_computers(client, admin, console, cloud):  # noqa: F811
    source = await _source(client, admin, console, "aws", "amazonaws.com", KEY_ID, KEY_SECRET)
    result = await console.scan(source)
    assert result["last_ok"], result["last_detail"]
    found = await console.found(source)
    users = {n: f["privileged"] for n, f in found.items() if f["kind"] == "account"}
    assert users == {"root-like": True, "ali": True, "reader": False}
    systems = {n: f["platform"] for n, f in found.items() if f["kind"] == "target"}
    # Windows by what AWS says, not by a name with "windows" in it.
    assert systems == {
        "10.1.0.1:22": "linux",
        "10.1.0.2:22": "linux",
        "10.2.0.3:3389": "windows",
    }
    assert found["10.1.0.1:22"]["detail"] == "windows-proxy, i-1, eu-west-1"


async def test_aws_says_what_is_missing(client, admin, console, cloud):  # noqa: F811
    source = await _source(client, admin, console, "aws", "amazonaws.com", KEY_ID, KEY_SECRET)
    cloud.denied = {("DescribeInstances", "me-south-1")}
    result = await console.scan(source)
    assert not result["last_ok"]
    assert "me-south-1: AWS refused DescribeInstances: AccessDenied" in result["last_detail"]
    cloud.secret = "rotated-elsewhere"
    result = await console.scan(source)
    assert "AWS refused the login" in result["last_detail"]
    assert "Not tried again" in result["last_detail"] and KEY_SECRET not in result["last_detail"]


async def test_aws_is_only_asked_at_its_own_address(client, admin, console, cloud):  # noqa: F811
    source = await _source(client, admin, console, "aws", "evil.example", KEY_ID, KEY_SECRET)
    result = await console.scan(source)
    assert not result["last_ok"] and "has to be amazonaws.com" in result["last_detail"]
    assert not cloud.asked


async def test_google_cloud_people_accounts_and_computers(client, admin, console, cloud):  # noqa: F811
    email = "pamx@isb-lab-1.iam.gserviceaccount.com"
    args = ("gcp", "googleapis.com", email)
    source = await _source(client, admin, console, *args, cloud.key_file())
    result = await console.scan(source)
    assert result["last_ok"], result["last_detail"]
    found = await console.found(source)
    users = {n: f["privileged"] for n, f in found.items() if f["kind"] == "account"}
    assert users == {
        "ali@corp.example": True,
        "sana@corp.example": False,
        email: False,
        "deploy@isb-lab-1.iam.gserviceaccount.com": True,
    }
    assert found[email]["status"] == "imported"
    systems = {n: f["platform"] for n, f in found.items() if f["kind"] == "target"}
    assert systems == {"10.9.0.2:22": "linux", "10.9.0.3:3389": "windows"}
    assert "elsewhere.example" not in {host for host, _ in cloud.asked}

    cloud.denied = {"compute.googleapis.com"}
    result = await console.scan(source)
    assert "refused to list the computers" in result["last_detail"]
    cloud.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    result = await console.scan(source)
    assert "refused the login" in result["last_detail"] and "invalid_grant" in result["last_detail"]


async def test_a_secret_that_is_no_key_file(client, admin, console, cloud):  # noqa: F811
    args = ("gcp", "googleapis.com", "x@y.iam.gserviceaccount.com")
    source = await _source(client, admin, console, *args, "just-a-password")
    result = await console.scan(source)
    assert "is not the key file" in result["last_detail"] and not cloud.asked


def test_the_signature_is_the_one_amazon_documents():
    """The worked example of Amazon's guide to Signature Version 4."""
    signed = aws.sign(
        "GET",
        "iam.amazonaws.com",
        "Action=ListUsers&Version=2010-05-08",
        b"",
        Credential("AKIDEXAMPLE", "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY"),  # gitleaks:allow
        region="us-east-1",
        service="iam",
        now=datetime(2015, 8, 30, 12, 36, tzinfo=UTC),
    )
    assert signed["Authorization"].endswith(
        "Signature=5d672d79c15b13162d9279b0855cfba6789a8edb4c82c400e06b5924a6f2b5d7"
    )
