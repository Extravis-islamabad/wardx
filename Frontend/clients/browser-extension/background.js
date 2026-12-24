/** Does the work, so it goes on when the popup closes (the "Connect" window closes it). */
import { createApi, NotConnected } from './lib/api.js';
import { connect } from './lib/connect.js';
import { fillForm } from './lib/fill.js';

const KEY = 'session';
// In memory only: gone when the browser closes, never on disk, not visible to pages.
const store = {
  get: async () => (await chrome.storage.session.get(KEY))[KEY] ?? null,
  set: (session) => chrome.storage.session.set({ [KEY]: session }),
  clear: () => chrome.storage.session.remove(KEY),
};
const api = createApi(store);

const hostOf = (url) => {
  try {
    const { protocol, hostname } = new URL(url);
    return /^https?:$/.test(protocol) ? hostname.toLowerCase() : null;
  } catch {
    return null;
  }
};

const actions = {
  async connect({ server }) {
    const { access_token, refresh_token } = await connect(server, chrome.identity);
    await store.set({ server, access_token, refresh_token });
  },
  async disconnect() {
    try {
      await api.disconnect();
    } catch (e) {
      if (!(e instanceof NotConnected)) throw e;
    }
    await store.clear();
  },
  me: () => api.me(),
  forSite: ({ host }) => api.forSite(host),
  search: ({ text }) => api.search(text),
  mine: () => api.mine(),
  giveBack: ({ id }) => api.giveBack(id),
  save: ({ entry }) => api.save(entry),
  /** For the clipboard, which only the popup reaches. */
  copy: async ({ accountId }) => (await api.take(accountId)).value,
  /** The password goes from here into the page; the popup never has it. */
  async fill({ accountId, tabId, host }) {
    if (hostOf((await chrome.tabs.get(tabId)).url) !== host) throw new Error('The page has changed. Open PAMX again.');
    const matching = await api.forSite(host);
    if (!matching.some((a) => a.id === accountId)) throw new Error('This credential is for another site');
    const secret = await api.take(accountId);
    const frames = await chrome.scripting.executeScript({
      target: { tabId, allFrames: true },
      func: fillForm,
      args: [host, secret.username, secret.value],
    });
    const filled = frames.map((f) => f.result).find(Boolean);
    if (!filled) throw new Error('There is no sign-in form on this page');
    return filled;
  },
};

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  // Only this extension's own pages; no page or other extension may ask for anything.
  const own = sender.id === chrome.runtime.id && sender.url?.startsWith(chrome.runtime.getURL(''));
  if (!own || !Object.hasOwn(actions, message?.action)) return false;
  actions[message.action](message).then(
    (data) => reply({ data }),
    (e) => reply({ error: e.message, notConnected: e instanceof NotConnected }),
  );
  return true;
});
