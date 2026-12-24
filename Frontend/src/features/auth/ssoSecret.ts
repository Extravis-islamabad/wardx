/**
 * The secret that ties a single sign-on to this tab: only its hash leaves the browser before the
 * person comes back, so an answer meant for someone else is of no use here.
 */
const KEY = 'pamx.sso';

const base64url = (bytes: Uint8Array) =>
  btoa(String.fromCharCode(...bytes))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '');

/** Keeps a new secret and returns its hash. */
export async function newSsoSecret(): Promise<string> {
  // Browsers have this only on https addresses and on localhost.
  if (!window.crypto?.subtle) throw new Error('Open PAMX at its https address to sign in this way.');
  const secret = base64url(crypto.getRandomValues(new Uint8Array(32)));
  sessionStorage.setItem(KEY, secret);
  return base64url(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(secret))));
}

/** What a provider sent the browser back with, once: the address and the store are cleared. */
export function takeSsoReturn(): { code: string; secret: string | null } | null {
  const code = new URLSearchParams(window.location.hash.slice(1)).get('sso');
  if (!code) return null;
  window.history.replaceState(window.history.state, '', window.location.pathname);
  try {
    const secret = sessionStorage.getItem(KEY);
    sessionStorage.removeItem(KEY);
    return { code, secret };
  } catch {
    return { code, secret: null };
  }
}
