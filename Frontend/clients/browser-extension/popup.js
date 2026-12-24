import { serverOf } from './lib/connect.js';
import { newPassword } from './lib/password.js';

const $ = (id) => document.getElementById(id);
const notice = $('notice');

function tell(text, bad = false) {
  notice.textContent = text;
  notice.classList.toggle('bad', bad);
  notice.hidden = !text;
}

/** Everything from PAMX goes through the background page, which holds the tokens. */
async function ask(action, more = {}) {
  const answer = await chrome.runtime.sendMessage({ action, ...more });
  if (answer?.notConnected) show(false);
  if (!answer || answer.error) throw new Error(answer?.error ?? 'PAMX does not answer');
  return answer.data;
}

/** Runs something a button started: no second click meanwhile, and a failure in words. */
async function run(button, work) {
  button.disabled = true;
  tell('');
  try {
    await work();
  } catch (e) {
    tell(e.message, true);
  } finally {
    button.disabled = false;
  }
}

function show(connected) {
  $('setup').hidden = connected;
  $('vault').hidden = !connected;
}

let tab = null;
let host = null;
let encrypted = true;
let server = '';

function button(label, work, main = false) {
  const b = document.createElement('button');
  b.type = 'button';
  b.textContent = label;
  if (main) b.className = 'main';
  b.addEventListener('click', () => run(b, () => work(b)));
  return b;
}

function row(title, detail, ...buttons) {
  const item = document.createElement('li');
  const text = document.createElement('div');
  const name = document.createElement('b');
  const more = document.createElement('small');
  name.textContent = title;
  more.textContent = detail;
  text.append(name, more);
  item.append(text, ...buttons);
  return item;
}

const openConsole = (path = '') => chrome.tabs.create({ url: `${server}/${path}` });

async function fill(account, pressed) {
  if (!encrypted && pressed.dataset.sure !== 'yes') {
    pressed.dataset.sure = 'yes';
    pressed.textContent = 'Fill anyway';
    throw new Error('This page is not encrypted: others on the network could read the password.');
  }
  const filled = await ask('fill', { accountId: account.id, tabId: tab.id, host });
  if (filled === 'username') tell('User name filled in. Go on to the next page, then press Fill again.');
  else window.close();
}

async function copy(account) {
  await navigator.clipboard.writeText(await ask('copy', { accountId: account.id }));
  tell('Password copied. Clear your clipboard when you are done.');
  await loadMine();
}

function accountRow(account, fits) {
  const where = account.personal ? 'My passwords' : account.safe.name;
  const buttons = [];
  if (!account.has_secret) buttons.push(button('Open', () => openConsole(`accounts/${account.id}`)));
  else if (account.requires_approval) buttons.push(button('Ask for access', () => openConsole(`accounts/${account.id}`)));
  else {
    buttons.push(button('Copy', () => copy(account)));
    if (fits) buttons.push(button('Fill', (b) => fill(account, b), true));
  }
  return row(account.username, `${account.target.name} · ${where}`, ...buttons);
}

async function loadSite() {
  $('site-title').textContent = host ? `For ${host}` : 'No web site in this tab';
  $('add').hidden = !host;
  if (!host) return;
  const accounts = await ask('forSite', { host });
  $('site').replaceChildren(...accounts.map((a) => accountRow(a, true)));
  if (!accounts.length) $('site').append(row('Nothing saved for this site', 'Save one below, or find it by name'));
}

async function loadMine() {
  const held = await ask('mine');
  $('mine-title').hidden = held.length === 0;
  $('mine').replaceChildren(
    ...held.map((c) =>
      row(
        c.account.username,
        `${c.account.target_name} · until ${new Date(c.expires_at).toLocaleTimeString([], { timeStyle: 'short' })}`,
        button('Give back', async () => {
          await ask('giveBack', { id: c.id });
          await loadMine();
        }),
      ),
    ),
  );
}

async function load() {
  const me = await ask('me');
  $('who').textContent = me.username;
  show(true);
  await Promise.all([loadSite(), loadMine()]);
}

$('connect-form').addEventListener('submit', (event) => {
  event.preventDefault();
  void run(event.submitter, async () => {
    try {
      server = serverOf($('server').value);
    } catch {
      throw new Error('This is not a web address');
    }
    // Asked for first: it has to follow the click directly, and may close this window.
    const granted = chrome.permissions.request({ origins: [`${server}/*`] });
    await chrome.storage.local.set({ server });
    if (!(await granted)) throw new Error('Without this permission the extension cannot reach PAMX');
    if (server.startsWith('http:')) tell('This PAMX is not encrypted: others on the network could read along.', true);
    await ask('connect', { server });
    await load();
  });
});

let typing;
$('search').addEventListener('input', () => {
  clearTimeout(typing);
  typing = setTimeout(async () => {
    const text = $('search').value.trim();
    try {
      const found = text.length < 2 ? [] : await ask('search', { text });
      if (text === $('search').value.trim()) $('found').replaceChildren(...found.map((a) => accountRow(a, false)));
    } catch (e) {
      tell(e.message, true);
    }
  }, 300);
});

$('make').addEventListener('click', () => {
  $('new-secret').value = newPassword();
});
$('show').addEventListener('click', () => {
  const hidden = $('new-secret').type === 'password';
  $('new-secret').type = hidden ? 'text' : 'password';
  $('show').textContent = hidden ? 'Hide' : 'Show';
  $('show').setAttribute('aria-pressed', String(hidden));
});
$('save-form').addEventListener('submit', (event) => {
  event.preventDefault();
  void run(event.submitter, async () => {
    const username = $('new-username').value.trim();
    await ask('save', {
      entry: { name: `${host} (${username})`.slice(0, 255), address: host, username, secret: $('new-secret').value },
    });
    event.target.reset();
    $('add').open = false;
    await loadSite();
    tell('Saved in “My passwords”. Press Fill to use it here.');
  });
});

$('console').addEventListener('click', () => void openConsole());
$('disconnect').addEventListener('click', (event) =>
  run(event.target, async () => {
    await ask('disconnect');
    $('who').textContent = '';
    show(false);
  }),
);

async function start() {
  server = (await chrome.storage.local.get('server')).server ?? '';
  $('server').value ||= server; // not over what was typed meanwhile
  [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  try {
    const url = new URL(tab?.url ?? '');
    if (/^https?:$/.test(url.protocol)) host = url.hostname.toLowerCase();
    encrypted = url.protocol === 'https:' || url.hostname === 'localhost';
  } catch {
    // A page of the browser itself: nothing to fill in there.
  }
  try {
    await load();
  } catch (e) {
    if ($('vault').hidden) show(false);
    else tell(e.message, true);
  }
}
void start();
