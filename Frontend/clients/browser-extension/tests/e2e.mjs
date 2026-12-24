/**
 * The extension in a real Chrome against a real PAMX: connect, save, fill, give back.
 *   node tests/e2e.mjs <built console> <address of the API> <admin password>
 * The console and the API stand behind one address, as they do in production.
 */
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';

const [, , dist, api, password] = process.argv;
const source = path.resolve(import.meta.dirname, '..');
const CHROME = process.env.CHROME ?? 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const TYPES = { '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png' };
const LOGIN =
  '<form onsubmit="return false"><input name="search"><input name="user"><input type="password" name="pw"></form>';

const server = http.createServer((q, r) => {
  const { pathname } = new URL(q.url, 'http://x');
  if (pathname.startsWith('/api/')) {
    const onward = http.request(new URL(q.url, api), { method: q.method, headers: q.headers }, (a) => {
      r.writeHead(a.statusCode, a.headers);
      a.pipe(r);
    });
    onward.on('error', () => r.writeHead(502).end());
    q.pipe(onward);
    return;
  }
  if (pathname === '/a-site') {
    r.setHeader('content-type', 'text/html');
    r.end(LOGIN);
    return;
  }
  const file = path.join(dist, pathname);
  const found = path.extname(pathname) && fs.existsSync(file);
  r.setHeader('content-type', found ? (TYPES[path.extname(file)] ?? 'application/octet-stream') : 'text/html');
  r.end(fs.readFileSync(found ? file : path.join(dist, 'index.html')));
});
await new Promise((done) => server.listen(0, 'localhost', done));
const base = `http://localhost:${server.address().port}`;

// Chrome's own question for the permission cannot be answered here, so it is granted up front.
const work = fs.mkdtempSync(path.join(os.tmpdir(), 'pamx-ext-'));
const extension = path.join(work, 'extension');
fs.cpSync(source, extension, { recursive: true, filter: (f) => path.basename(f) !== 'tests' });
const manifest = JSON.parse(fs.readFileSync(path.join(extension, 'manifest.json'), 'utf8'));
manifest.host_permissions = ['http://localhost/*'];
fs.writeFileSync(path.join(extension, 'manifest.json'), JSON.stringify(manifest));

const chrome = spawn(
  CHROME,
  [
    '--headless=new',
    '--disable-gpu',
    '--no-first-run',
    '--remote-debugging-pipe',
    '--enable-unsafe-extension-debugging',
    ...(process.env.CI ? ['--no-sandbox'] : []),
    `--user-data-dir=${path.join(work, 'profile')}`,
    'about:blank',
  ],
  { stdio: ['ignore', 'ignore', 'ignore', 'pipe', 'pipe'] },
);
const over = (code, text) => {
  console.log(text);
  chrome.kill();
  process.exit(code);
};
setTimeout(() => over(1, 'FAILED: took too long'), 90_000).unref();

const waiting = new Map();
let last = 0;
let rest = '';
chrome.stdio[4].on('data', (data) => {
  const parts = (rest + data).split('\0');
  rest = parts.pop();
  for (const part of parts) {
    const { id, result, error } = JSON.parse(part);
    if (id) waiting.get(id)?.(error ? { error } : result);
  }
});
const send = (method, params = {}, sessionId = undefined) =>
  new Promise((done) => {
    waiting.set(++last, done);
    chrome.stdio[3].write(`${JSON.stringify({ id: last, method, params, sessionId })}\0`);
  });
const pause = (ms) => new Promise((done) => setTimeout(done, ms));

class Page {
  constructor(session) {
    this.session = session;
  }
  static async attach(targetId) {
    return new Page((await send('Target.attachToTarget', { targetId, flatten: true })).sessionId);
  }
  static async open(url) {
    return Page.attach((await send('Target.createTarget', { url })).targetId);
  }
  static async find(part) {
    for (let i = 0; i < 80; i++) {
      const found = (await send('Target.getTargets')).targetInfos.find((t) => t.url.includes(part));
      if (found) return Page.attach(found.targetId);
      await pause(250);
    }
    return over(1, `FAILED: no page ${part}`);
  }
  async js(expression) {
    const { result, exceptionDetails } = await send(
      'Runtime.evaluate',
      { expression, awaitPromise: true, returnByValue: true, userGesture: true },
      this.session,
    );
    if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text);
    return result?.value;
  }
  async until(what, expression) {
    for (let i = 0; i < 80; i++) {
      if (await this.js(expression).catch(() => false)) return console.log('ok:', what);
      await pause(250);
    }
    return over(1, `FAILED: ${what}\n${await this.js('document.body.innerText.slice(0, 800)')}`);
  }
  async press(label) {
    const wanted = JSON.stringify(label);
    const button = `[...document.querySelectorAll('button')].find((b) => b.innerText.trim() === ${wanted} && !b.disabled && b.offsetParent)`;
    await this.until(`button ${label}`, `!!${button}`);
    await this.js(`${button}.click()`);
  }
  async type(id, value) {
    await this.until(`field ${id}`, `!!document.getElementById('${id}')`);
    await this.js(`(() => {
      const e = document.getElementById('${id}');
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(e, ${JSON.stringify(value)});
      e.dispatchEvent(new Event('input', { bubbles: true }));
    })()`);
  }
  async shot(name) {
    if (!process.env.SHOTS) return;
    const { data } = await send('Page.captureScreenshot', { format: 'png' }, this.session);
    fs.writeFileSync(path.join(process.env.SHOTS, name), Buffer.from(data, 'base64'));
  }
}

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
