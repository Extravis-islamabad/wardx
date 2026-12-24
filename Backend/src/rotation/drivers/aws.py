"""Amazon Web Services: the users of an account and its computers (DISCOVERY.md), and new access
keys (CLOUD_KEYS.md).

The login is an access key: its id is the user name, its secret the password. Looking around takes
the actions of the managed policy SecurityAudit; a key changes itself with iam:ListAccessKeys,
CreateAccessKey and DeleteAccessKey on its own user. The query APIs of STS, IAM and EC2 are called
directly, signed with Signature Version 4.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import re
import secrets
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlencode
from xml.etree import ElementTree

from src.core.enums import Platform, Protocol
from src.rotation.drivers.base import (
    AccountRef,
    Capability,
    Credential,
    DriverContext,
    DriverError,
    FoundAccount,
    FoundSystem,
    Identity,
    Issued,
    Outcome,
    StepResult,
    TargetRef,
)
from src.rotation.policy import PasswordPolicy, platform_default
from src.transport import cloud_http

# Address of the target -> where STS and IAM are, and the region they are signed for.
_HOMES = {
    "amazonaws.com": ("sts.amazonaws.com", "iam.amazonaws.com", "us-east-1"),
    "amazonaws.com.cn": (
        "sts.cn-north-1.amazonaws.com.cn",
        "iam.cn-north-1.amazonaws.com.cn",
        "cn-north-1",
    ),
}
_FORM = "application/x-www-form-urlencoded; charset=utf-8"
_WRONG_KEY = {
    "InvalidClientTokenId",
    "SignatureDoesNotMatch",
    "AuthFailure",
    "InvalidAccessKeyId",
    "ExpiredToken",
}
_IAM = "2010-05-08"
_KEYS_PER_USER = 2  # AWS's own limit
_ADMIN_POLICIES = {"AdministratorAccess", "IAMFullAccess"}
_REGIONS_AT_ONCE = 5
_GONE = {"terminated", "shutting-down"}


def sign(
    method: str,
    host: str,
    query: str,
    body: bytes,
    login: Credential,
    *,
    region: str,
    service: str,
    now: datetime,
) -> dict[str, str]:
    """The headers of a request to ``https://host/?query``, signed (Signature Version 4)."""
    stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    scope, names = f"{day}/{region}/{service}/aws4_request", "content-type;host;x-amz-date"
    asked = "\n".join(
        [
            method,
            "/",
            query,
            f"content-type:{_FORM}",
            f"host:{host}",
            f"x-amz-date:{stamp}",
            "",
            names,
            hashlib.sha256(body).hexdigest(),
        ]
    )
    text = "\n".join(["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(asked.encode()).hexdigest()])
    key = f"AWS4{login.secret}".encode()
    for part in (day, region, service, "aws4_request"):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    signature = hmac.new(key, text.encode(), hashlib.sha256).hexdigest()
    return {
        "Content-Type": _FORM,
        "X-Amz-Date": stamp,
        "Authorization": f"AWS4-HMAC-SHA256 Credential={login.username}/{scope}, "
        f"SignedHeaders={names}, Signature={signature}",
    }


def _tree(data: bytes) -> ElementTree.Element:
    """The answer without XML namespaces."""
    root = ElementTree.fromstring(data)  # noqa: S314 - from AWS itself, over checked TLS
    for node in root.iter():
        node.tag = node.tag.rpartition("}")[2]
    return root


@dataclass
class AwsSession:
    login: Credential
    domain: str
    timeout: float

    async def ask(
        self, service: str, version: str, action: str, region: str | None = None, **more: str
    ) -> ElementTree.Element:
        sts, iam, home = _HOMES[self.domain]
        host = {"sts": sts, "iam": iam}.get(service) or f"ec2.{region or home}.{self.domain}"
        body = urlencode({"Action": action, "Version": version, **more}).encode()
        signed = sign(
            "POST",
            host,
            "",
            body,
            self.login,
            region=region or home,
            service=service,
            now=datetime.now(UTC),
        )
        try:
            status, data = await cloud_http.call(
                "POST", f"https://{host}/", signed, body, timeout=self.timeout
            )
            root = _tree(data)
        except cloud_http.CloudUnreachable as exc:
            raise DriverError(StepResult(Outcome.UNREACHABLE, str(exc))) from exc
        except ElementTree.ParseError as exc:
            raise DriverError(StepResult(Outcome.UNREACHABLE, f"{host} gave no answer")) from exc
        if status == 200:
            return root
        code, says = root.findtext(".//Code") or str(status), root.findtext(".//Message") or ""
        if code in _WRONG_KEY:
            detail = f"AWS refused the login with access key {self.login.username} ({code})"
            raise DriverError(StepResult(Outcome.AUTH_FAILED, detail))
        busy = status >= 500 or "Throttling" in code or code == "RequestLimitExceeded"
        outcome = Outcome.UNREACHABLE if busy else Outcome.REJECTED_BY_DEVICE
        raise DriverError(StepResult(outcome, f"AWS refused {action}: {code}. {says}"[:400]))

    async def pages(
        self, service: str, version: str, action: str, cursor: tuple[str, str], **more: str
    ) -> AsyncIterator[ElementTree.Element]:
        """``cursor``: the answer's field for the next page, and the parameter it goes into."""
        region = more.pop("region", None)
        while True:
            page = await self.ask(service, version, action, region, **more)
            yield page
            following = page.findtext(f".//{cursor[0]}")
            if not following:
                return
            more[cursor[1]] = following

    async def close(self) -> None:
        return None


def _policies(node: ElementTree.Element) -> set[str]:
    return {n.text or "" for n in node.findall("AttachedManagedPolicies/member/PolicyName")}


class AwsDriver:
    platform = Platform.AWS
    protocols = frozenset({Protocol.API})
    # Nothing to pin: the certificate is AWS's own, checked against the public authorities.
    identities: frozenset[Identity] = frozenset()
    capabilities = frozenset(
        {
            Capability.VERIFY,
            Capability.CHANGE_SELF,
            Capability.CHANGE_VIA_RECONCILE,
            Capability.ISSUED,
        }
    )
    # A key of an attempt that broke off is seen in the list: ``issue`` then refuses.
    asks_again = True
    default_policy: PasswordPolicy = platform_default(Platform.AWS)

    async def connect(self, target: TargetRef, login: Credential, ctx: DriverContext) -> AwsSession:
        domain = target.address.lower().strip(".")
        if domain not in _HOMES:
            detail = f"{target.name}: the address has to be amazonaws.com or amazonaws.com.cn"
            raise DriverError(StepResult(Outcome.REFUSED, detail))
        if not re.fullmatch(r"[A-Z0-9]{16,128}", login.username):
            detail = f"{login.username[:40]} is not the id of an access key (like AKIA...)"
            raise DriverError(StepResult(Outcome.REFUSED, detail))
        session = AwsSession(login, domain, ctx.command_timeout)
        await session.ask("sts", "2011-06-15", "GetCallerIdentity")
        return session

    async def verify(
        self, target: TargetRef, account: AccountRef, secret: str, ctx: DriverContext
    ) -> StepResult:
        try:
            await self.connect(target, Credential(account.username, secret), ctx)
        except DriverError as exc:
            return exc.result
        return StepResult(Outcome.OK, f"AWS accepts access key {account.username}")

    @staticmethod
    def wrong_secret(current: str) -> str:
        return secrets.token_urlsafe(30)

    @staticmethod
    async def _user(session: AwsSession, account: AccountRef, ctx: DriverContext) -> dict[str, str]:
        """Whose key it is: without a name AWS takes the user that signs the request."""
        if not ctx.via_reconcile:
            return {}
        answer = await session.ask(
            "iam", _IAM, "GetAccessKeyLastUsed", AccessKeyId=account.username
        )
        return {"UserName": answer.findtext(".//UserName") or ""}

    async def issue(
        self, session: AwsSession, account: AccountRef, ctx: DriverContext
    ) -> tuple[StepResult, Issued | None]:
        try:
            user = await self._user(session, account, ctx)
            listed = await session.ask("iam", _IAM, "ListAccessKeys", **user)
            keys = [
                f"{k.findtext('AccessKeyId')} ({(k.findtext('Status') or '').lower()}, made "
                f"{(k.findtext('CreateDate') or '')[:16]})"
                for k in listed.findall(".//AccessKeyMetadata/member")
            ]
            if len(keys) >= _KEYS_PER_USER:
                detail = (
                    f"The user already has two keys, as many as AWS allows: {', '.join(keys)}. "
                    "Delete the one nobody uses, then rotate again. Nothing was changed"
                )
                return StepResult(Outcome.REJECTED_BY_DEVICE, detail), None
            made = await session.ask("iam", _IAM, "CreateAccessKey", **user)
        except DriverError as exc:
            return exc.result, None
        ident, secret = made.findtext(".//AccessKeyId"), made.findtext(".//SecretAccessKey")
        if not ident or not secret:
            return StepResult(Outcome.AMBIGUOUS, "AWS answered without a key"), None
        ctx.transcript.add_secret(secret)
        return StepResult(Outcome.OK, f"AWS made access key {ident}"), Issued(secret, ident)

    async def take_off(
        self,
        session: AwsSession,
        account: AccountRef,
        value: str,
        kept: str | None,
        ctx: DriverContext,
    ) -> StepResult:
        try:
            user = await self._user(session, account, ctx)
            await session.ask("iam", _IAM, "DeleteAccessKey", AccessKeyId=account.username, **user)
        except DriverError as exc:
            if "NoSuchEntity" not in exc.result.detail:
                return exc.result
            return StepResult(Outcome.OK, f"AWS has no access key {account.username} any more")
        return StepResult(Outcome.OK, f"access key {account.username} deleted")

    async def list_accounts(self, session: AwsSession, ctx: DriverContext) -> list[FoundAccount]:
        users: list[tuple[str, set[str], set[str]]] = []
        groups: dict[str, set[str]] = {}
        only = {"Filter.member.1": "User", "Filter.member.2": "Group"}
        async for page in session.pages(
            "iam", "2010-05-08", "GetAccountAuthorizationDetails", ("Marker", "Marker"), **only
        ):
            for node in page.findall(".//GroupDetailList/member"):
                groups[node.findtext("GroupName") or ""] = _policies(node)
            for node in page.findall(".//UserDetailList/member"):
                member_of = {g.text or "" for g in node.findall("GroupList/member")}
                users.append((node.findtext("UserName") or "", _policies(node), member_of))
        found = []
        for name, own, member_of in users:
            held = own.union(*(groups.get(g, set()) for g in member_of))
            detail = (
                f"IAM user, groups: {', '.join(sorted(member_of))}" if member_of else "IAM user"
            )
            found.append(FoundAccount(name, bool(held & _ADMIN_POLICIES), detail[:300]))
        return found

    async def list_systems(self, session: AwsSession, ctx: DriverContext) -> list[FoundSystem]:
        answer = await session.ask("ec2", "2016-11-15", "DescribeRegions")
        regions = [n.text for n in answer.findall(".//regionInfo/item/regionName") if n.text]
        slots = asyncio.Semaphore(_REGIONS_AT_ONCE)

        async def one(region: str) -> list[FoundSystem]:
            async with slots:
                try:
                    return await self._instances(session, region)
                except DriverError as exc:
                    result = StepResult(exc.result.outcome, f"{region}: {exc.result.detail}"[:400])
                    raise DriverError(result) from exc

        return [s for part in await asyncio.gather(*map(one, regions)) for s in part]

    @staticmethod
    async def _instances(session: AwsSession, region: str) -> list[FoundSystem]:
        found = []
        async for page in session.pages(
            "ec2",
            "2016-11-15",
            "DescribeInstances",
            ("nextToken", "NextToken"),
            region=region,
            MaxResults="500",
        ):
            for node in page.findall(".//reservationSet/item/instancesSet/item"):
                address = node.findtext("privateIpAddress")
                if not address or node.findtext("instanceState/name") in _GONE:
                    continue
                tags = {t.findtext("key"): t.findtext("value") for t in node.findall("tagSet/item")}
                named = [tags.get("Name"), node.findtext("instanceId"), region]
                found.append(
                    FoundSystem(
                        address,
                        ", ".join(x for x in named if x)[:300],
                        windows=(node.findtext("platform") or "").lower() == "windows",
                    )
                )
        return found
