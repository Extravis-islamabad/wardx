/** Connecting to PAMX: the person agrees in the console, and this extension gets tokens of its
 *  own. It never sees their password (Backend/docs/phase1/CONNECTED_APPS.md). */

const base64url = (bytes) =>
  btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');

const random = (length) => base64url(crypto.getRandomValues(new Uint8Array(length)));

/** `https://pamx.example.com`, from whatever was typed. */
export function serverOf(typed) {
  const text = typed.trim();
  const url = new URL(/^https?:\/\//i.test(text) ? text : `https://${text}`);
  return url.origin;
}

export function browserName(agent = navigator.userAgent) {
  const browser = /Edg\//.test(agent) ? 'Edge' : /Firefox\//.test(agent) ? 'Firefox' : 'Chrome';
  const system = /Windows/.test(agent) ? 'Windows' : /Mac OS/.test(agent) ? 'macOS' : /CrOS/.test(agent) ? 'ChromeOS' : 'Linux';
  return `${browser} on ${system}`;
}

/** Opens the console's "Connect" page and returns the tokens. `identity`: chrome.identity. */
export async function connect(server, identity) {
  const verifier = random(48);
  const state = random(16);
  const challenge = base64url(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier)));
  const redirect = identity.getRedirectURL('pamx');
  const asked = new URLSearchParams({ kind: 'browser', name: browserName(), challenge, redirect, state });
  const back = await identity.launchWebAuthFlow({ url: `${server}/connect#${asked}`, interactive: true });
  const answer = new URL(back).searchParams;
  if (!answer.get('code') || answer.get('state') !== state) throw new Error('PAMX was not connected');
  const response = await fetch(`${server}/api/v1/auth/apps/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ code: answer.get('code'), verifier }),
  });
  if (!response.ok) throw new Error('PAMX did not accept the connection. Try again.');
  return (await response.json()).data;
}
