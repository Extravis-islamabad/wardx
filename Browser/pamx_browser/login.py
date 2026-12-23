"""Signs in to a site with the vaulted password, before the picture is shown to anyone.

The fields are found by themselves on most sites; a target can name them (CSS selectors) where
that fails. Everything runs in a world of its own, so the page's scripts cannot interfere with
the search, and the text is typed as input events, which every kind of form understands.
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field

from pamx_browser.cdp import Cdp, CdpError

FORM_SECONDS = 15  # for a sign-in form to show up
RESULT_SECONDS = 10  # for the password field to go away afterwards
_POLL = 0.25
_SETTLED = 4  # looks in a row that found a user name but no password: a two-step form

_FIND = """
(() => {
  const want = %s;
  const docs = [document];
  for (const f of document.querySelectorAll('iframe, frame')) {
    try { if (f.contentDocument) docs.push(f.contentDocument); } catch (e) { /* another site */ }
  }
  const shown = (e) => {
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.display !== 'none'
      && !e.disabled && !e.readOnly;
  };
  const pick = (css) => {
    for (const d of docs) for (const e of d.querySelectorAll(css)) if (shown(e)) return e;
    return null;
  };
  const NAMES = 'input:not([type]), input[type=text], input[type=email], input[type=tel]';
  const password = pick(want.password || 'input[type=password]');
  let username = null;
  if (want.username) username = pick(want.username);
  else if (password) {
    const all = [...(password.form || password.ownerDocument).querySelectorAll(NAMES)].filter(shown);
    const before = all.filter((e) =>
      e.compareDocumentPosition(password) & Node.DOCUMENT_POSITION_FOLLOWING);
    username = all.find((e) => /username/.test(e.autocomplete)) || before.pop() || null;
  } else {
    username = pick('input[autocomplete*=username]') || pick('input[type=email]')
      || pick('form input[name*=user i], form input[id*=user i], form input[name*=login i]');
  }
  globalThis.pamx = { username, password, submit: want.submit ? pick(want.submit) : null };
  return { username: !!username, password: !!password, submit: !!globalThis.pamx.submit,
           ready: document.readyState === 'complete' };
})()
"""
_FOCUS = (
    "(() => { const e = globalThis.pamx.%s; e.focus(); e.select && e.select(); return true; })()"
)
_CLICK = "(() => { globalThis.pamx.submit.click(); return true; })()"
_CLEAR = """
(() => {
  const e = globalThis.pamx && globalThis.pamx.password;
  if (!e) return false;
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(e, '');
  e.dispatchEvent(new Event('input', { bubbles: true }));
  return true;
})()
"""


class SiteUnreachable(Exception):
    pass


@dataclass
class SignIn:
    url: str
    username: str
    password: str
    origin: str
    selectors: dict = field(default_factory=dict)


class LoginRunner:
    def __init__(self, cdp: Cdp, how: SignIn) -> None:
        self._cdp = cdp
        self._how = how
        self._basic = 0
        self._tasks: set[asyncio.Task] = set()

    async def run(self) -> bool:
        """True when the sign-in was sent and its form went away."""
        cdp = self._cdp
        cdp.on_event(self._event)
        await cdp.call("Page.enable")
        # Sites that ask in a browser box (HTTP authentication) instead of a form.
        await cdp.call("Fetch.enable", handleAuthRequests=True, patterns=[{"urlPattern": "*"}])
        try:
            opened = await cdp.call("Page.navigate", wait_seconds=30, url=self._how.url)
            if error := opened.get("errorText"):
                raise SiteUnreachable(error.removeprefix("net::"))
            done = await self._form()
        finally:
            await self._leave()
        return done

    def _event(self, method: str, params: dict) -> None:
        if method == "Fetch.requestPaused":
            self._later("Fetch.continueRequest", requestId=params["requestId"])
        elif method == "Fetch.authRequired":
            asked = params["authChallenge"]
            ours = asked.get("source") != "Proxy" and asked["origin"] == self._how.origin
            answer = {"response": "CancelAuth"}
            if ours and self._basic == 0:
                self._basic += 1
                answer = {
                    "response": "ProvideCredentials",
                    "username": self._how.username,
                    "password": self._how.password,
                }
            elif ours:
                self._basic += 1  # asked again: refused
            self._later(
                "Fetch.continueWithAuth",
                requestId=params["requestId"],
                authChallengeResponse=answer,
            )
        elif method == "Page.javascriptDialogOpening":
            self._later("Page.handleJavaScriptDialog", accept=True)

    def _later(self, method: str, **params) -> None:
        async def send() -> None:
            try:
                await self._cdp.call(method, **params)
            except CdpError:
                pass  # the request is gone

        task = asyncio.create_task(send())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _form(self) -> bool:
        name_sent, alone = False, 0
        until = time.monotonic() + FORM_SECONDS
        while time.monotonic() < until:
            seen = await self._look()
            if seen.get("password"):
                if seen["username"]:
                    await self._type("username", self._how.username)
                await self._type("password", self._how.password)
                await self._submit(seen)
                return await self._gone()
            alone = alone + 1 if seen.get("username") and seen.get("ready") else 0
            if alone >= _SETTLED and not name_sent:
                await self._type("username", self._how.username)
                await self._submit(seen)
                name_sent, until = True, time.monotonic() + FORM_SECONDS
            if self._basic and seen.get("ready"):
                return self._basic == 1
            await asyncio.sleep(_POLL)
        return False

    async def _gone(self) -> bool:
        until = time.monotonic() + RESULT_SECONDS
        clear = 0
        while time.monotonic() < until:
            await asyncio.sleep(_POLL)
            seen = await self._look()
            clear = clear + 1 if seen.get("ready") and not seen.get("password") else 0
            if clear >= 2:
                return True
        return False

    async def _look(self) -> dict:
        try:
            return await self._run(_FIND % json.dumps(self._how.selectors))
        except CdpError:
            return {}  # between two pages

    async def _run(self, script: str):
        tree = await self._cdp.call("Page.getFrameTree")
        world = await self._cdp.call(
            "Page.createIsolatedWorld",
            frameId=tree["frameTree"]["frame"]["id"],
            worldName="pamx",
        )
        out = await self._cdp.call(
            "Runtime.evaluate",
            expression=script,
            contextId=world["executionContextId"],
            returnByValue=True,
        )
        if "exceptionDetails" in out:
            raise CdpError("the page changed")
        return out["result"].get("value")

    async def _type(self, name: str, value: str) -> None:
        await self._run(_FOCUS % name)
        await self._cdp.call("Input.insertText", text=value)

    async def _submit(self, seen: dict) -> None:
        if seen.get("submit"):
            await self._run(_CLICK)
            return
        key = {"key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13}
        await self._cdp.call("Input.dispatchKeyEvent", type="keyDown", text="\r", **key)
        await self._cdp.call("Input.dispatchKeyEvent", type="keyUp", **key)

    async def _leave(self) -> None:
        """Nothing of the sign-in stays where the user could go back to it."""
        for method, params in (
            ("Runtime.evaluate", {"expression": "0"}),
            ("Fetch.disable", {}),
            ("Page.resetNavigationHistory", {}),
        ):
            try:
                await self._cdp.call(method, **params)
            except CdpError:
                pass
        try:
            await self._look()
            await self._run(_CLEAR)
        except CdpError:
            pass
