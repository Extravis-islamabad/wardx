/**
 * A built console, a PAMX behind it at one address as in production, and a real Chrome.
 * For the tests of the browser extension and of the console as an app on a phone.
 */
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import http from 'node:http';
import https from 'node:https';
import path from 'node:path';

const CHROME = process.env.CHROME ?? 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const TYPES = {
  '.js': 'text/javascript',
  '.css': 'text/css',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.html': 'text/html',
  '.webmanifest': 'application/manifest+json',
};

/** `pages`: more pages by path; `tls`: key and certificate, for https. */
export async function serve(dist, api, { pages = {}, tls } = {}) {
  const answer = (q, r) => {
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
    if (pages[pathname]) {
      r.setHeader('content-type', 'text/html');
      r.end(pages[pathname]);
      return;
    }
    const file = path.join(dist, pathname);
    const found = path.extname(pathname) && fs.existsSync(file);
    r.setHeader('content-type', found ? (TYPES[path.extname(file)] ?? 'application/octet-stream') : 'text/html');
    r.end(fs.readFileSync(found ? file : path.join(dist, 'index.html')));
  };
  const server = tls ? https.createServer(tls, answer) : http.createServer(answer);
  await new Promise((done) => server.listen(0, 'localhost', done));
  const base = `${tls ? 'https' : 'http'}://localhost:${server.address().port}`;
  const stop = () => {
    server.closeAllConnections();
    server.close();
  };
  return { base, stop };
}

/** Chrome with a new profile below `work`; the process ends with `over`. */
export function start(work, options = []) {
  const chrome = spawn(
    CHROME,
    [
      '--headless=new',
      '--disable-gpu',
      '--no-first-run',
      '--remote-debugging-pipe',
      ...options,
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
  const heard = new Map();
  let last = 0;
  let rest = '';
  chrome.stdio[4].on('data', (data) => {
    const parts = (rest + data).split('\0');
    rest = parts.pop();
    for (const part of parts) {
      const { id, result, error, method, params, sessionId } = JSON.parse(part);
      if (method) heard.get(`${sessionId} ${method}`)?.(params);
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
        const found = (await send('Target.getTargets')).targetInfos.find((t) => t.type === 'page' && t.url.includes(part));
        if (found) return Page.attach(found.targetId);
        await pause(250);
      }
      return over(1, `FAILED: no page ${part}`);
    }
    on(method, then) {
      heard.set(`${this.session} ${method}`, then);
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
    async until(what, expression, seconds = 20) {
      for (let i = 0; i < seconds * 4; i++) {
        if (await this.js(expression).catch(() => false)) return console.log('ok:', what);
        await pause(250);
      }
      return over(1, `FAILED: ${what}\n${await this.js('self.document?.body.innerText.slice(0, 800)')}`);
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

  return { Page, send, over, pause };
}
