/** Calls to PAMX with the extension's own tokens, renewed when they run out. */

export class NotConnected extends Error {
  constructor() {
    super('Connect to PAMX first');
    this.name = 'NotConnected';
  }
}

/** `store`: {get(), set(session), clear()}, a session being {server, access_token, refresh_token}. */
export function createApi(store, fetcher = fetch) {
  let renewing = null;

  const send = (session, method, path, body) =>
    fetcher(`${session.server}/api/v1/${path}`, {
      method,
      headers: {
        Authorization: `Bearer ${session.access_token}`,
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });

  async function renew(session) {
    const response = await fetcher(`${session.server}/api/v1/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: session.refresh_token }),
    });
    if (response.status === 401) {
      await store.clear();
      throw new NotConnected();
    }
    if (!response.ok) throw new Error('PAMX does not answer. Try again later.');
    const { access_token, refresh_token } = (await response.json()).data;
    const next = { ...session, access_token, refresh_token };
    await store.set(next);
    return next;
  }

  async function call(method, path, body) {
    let session = await store.get();
    if (!session) throw new NotConnected();
    let response = await send(session, method, path, body);
    if (response.status === 401) {
      renewing ??= renew(session).finally(() => {
        renewing = null;
      });
      session = await renewing;
      response = await send(session, method, path, body);
    }
    const answer = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(answer.error?.message ?? `PAMX answered ${response.status}`);
    return answer.data;
  }

  /** The secret, through the person's check-out: the one they hold already, or a new one. */
  async function take(accountId) {
    const held = (await mine()).find((c) => c.account.id === accountId);
    const checkout = held ?? (await call('POST', 'checkouts', { account_id: accountId, reason: 'Browser extension' }));
    return call('POST', `checkouts/${checkout.id}/reveal`);
  }

  const mine = async () => (await call('GET', 'checkouts?mine=true&status=active&page_size=100')) ?? [];

  return {
    me: () => call('GET', 'auth/me'),
    forSite: (host) => call('GET', `accounts/for-site?${new URLSearchParams({ host })}`),
    search: (text) => call('GET', `accounts?${new URLSearchParams({ search: text, page_size: '20' })}`),
    mine,
    take,
    giveBack: (checkoutId) => call('POST', `checkouts/${checkoutId}/checkin`),
    save: (entry) => call('POST', 'personal/accounts', entry),
    disconnect: () => call('DELETE', 'auth/apps/current'),
  };
}
