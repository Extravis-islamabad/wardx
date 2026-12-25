/**
 * The extension in a real Chrome against a real PAMX: connect, save, fill, give back.
 *   node tests/e2e.mjs <built console> <address of the API> <admin password>
 * The console and the API stand behind one address, as they do in production.
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { serve, start } from '../../testing/browser.mjs';

const [, , dist, api, password] = process.argv;
const source = path.resolve(import.meta.dirname, '..');
const LOGIN =
  '<form onsubmit="return false"><input name="search"><input name="user"><input type="password" name="pw"></form>';

const { base } = await serve(dist, api, { pages: { '/a-site': LOGIN } });

// Chrome's own question for the permission cannot be answered here, so it is granted up front.
const work = fs.mkdtempSync(path.join(os.tmpdir(), 'pamx-ext-'));
const extension = path.join(work, 'extension');
fs.cpSync(source, extension, { recursive: true, filter: (f) => path.basename(f) !== 'tests' });
const manifest = JSON.parse(fs.readFileSync(path.join(extension, 'manifest.json'), 'utf8'));
manifest.host_permissions = ['http://localhost/*'];
fs.writeFileSync(path.join(extension, 'manifest.json'), JSON.stringify(manifest));

const { Page, send, over, pause } = start(work, ['--enable-unsafe-extension-debugging']);

const loaded = await send('Extensions.loadUnpacked', { path: extension });
if (!loaded.id) over(1, `FAILED: ${JSON.stringify(loaded)}`);
console.log('ok: loaded as', loaded.id);

const popup = await Page.open(`chrome-extension://${loaded.id}/popup.html`);
await popup.type('server', base);
await popup.press('Connect');

// The window it opened: not signed in there yet, and after signing in it is back at the question.
const consent = await Page.find('localhost');
await consent.type('login-username', 'admin');
await consent.type('login-password', password);
await consent.press('Sign in');
await consent.until('the question', `document.body.innerText.includes('It will use PAMX as admin')`);
await consent.shot('connect.png');
await consent.press('Connect');
await popup.until('connected', `document.getElementById('who').textContent === 'admin'`);

const ask = (message) => popup.js(`chrome.runtime.sendMessage(${JSON.stringify(message)})`);
const secret = 'Saved-By-The-Extension-1'; // gitleaks:allow
const entry = { name: 'A site', address: 'localhost', username: 'sana', secret };
const made = await ask({ action: 'save', entry });
if (!made.data) over(1, `FAILED: save ${JSON.stringify(made)}`);
await ask({ action: 'save', entry: { ...entry, name: 'Another', address: 'localhost.example' } });

const site = await Page.open(`${base}/a-site`);
await site.until('a sign-in page', `!!document.forms[0]?.pw`);
const tabId = await popup.js(`chrome.tabs.query({}).then((t) => t.find((x) => x.url?.endsWith('/a-site')).id)`);
const fill = (accountId, host = 'localhost') => ask({ action: 'fill', accountId, tabId, host });
const filled = await fill(made.data.id);
if (filled.data !== 'both') over(1, `FAILED: fill ${JSON.stringify(filled)}`);
await site.until(
  'filled in',
  `(({ user, pw, search }) => user.value === 'sana' && pw.value === '${secret}' && !search.value)(document.forms[0])`,
);
const elsewhere = await fill(made.data.id, 'localhost.example');
if (!elsewhere.error) over(1, 'FAILED: filled for another site');
console.log('ok: refused for another site:', elsewhere.error);

await popup.js('location.reload()');
await popup.until('held account listed', `document.getElementById('mine').innerText.includes('sana')`);
await popup.type('search', 'Another');
await popup.until('found by name', `document.getElementById('found').innerText.includes('Another')`);
await popup.shot('popup.png');
await popup.press('Give back');
await popup.until('given back', `document.getElementById('mine-title').hidden`);
await popup.press('Disconnect');
await popup.until('disconnected', `!document.getElementById('setup').hidden`);
if ((await ask({ action: 'mine' })).notConnected !== true) over(1, 'FAILED: still connected');
over(0, 'ALL OK');
