/**
 * The console as an app on a phone, in a real Chrome against a real PAMX: notifications turned on
 * and shown, the page opened from one, PAMX out of reach, and nothing left after signing out.
 *   node phone.e2e.mjs <built console> <address of the API> <admin password>
 * REAL=1 sends one through Google's push service too, which needs the internet.
 */
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { serve, start } from './browser.mjs';

const [, , dist, api, password] = process.argv;
const work = fs.mkdtempSync(path.join(os.tmpdir(), 'pamx-phone-'));
const [key, cert] = ['key', 'cert'].map((f) => path.join(work, f));
execFileSync('openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-subj', '/CN=localhost', '-keyout', key, '-out', cert], {
  stdio: 'ignore',
  env: { ...process.env, MSYS_NO_PATHCONV: '1' },
});
const { base, stop } = await serve(dist, api, { tls: { key: fs.readFileSync(key), cert: fs.readFileSync(cert) } });
const { Page, send, over, pause } = start(work, ['--ignore-certificate-errors', '--window-size=390,844']);

await send('Browser.grantPermissions', { origin: base, permissions: ['notifications'] });
const page = await Page.open(`${base}/?about=request`);
await page.type('login-username', 'admin');
await page.type('login-password', password);
await page.press('Sign in');
await page.until('signing in leads to the requests', `location.pathname === '/requests'`);
await page.until('the service worker runs', `navigator.serviceWorker.ready.then((r) => !!r.active)`);
const { errors, installabilityErrors } = await send('Page.getAppManifest', {}, page.session).then(async (m) => ({
  errors: m.errors,
  ...(await send('Page.getInstallabilityErrors', {}, page.session)),
}));
// "in-incognito" and the like are about this Chrome, not about the console.
const missing = installabilityErrors.filter((e) => /manifest|icon|name|url|worker|display/.test(e.errorId));
if (errors.length || missing.length) over(1, `FAILED: not installable ${JSON.stringify([errors, missing])}`);
console.log('ok: installable');

// What the worker shows is noted: whether the system then really does is not up to PAMX, and a
// machine without a screen has nowhere to.
const { targetInfos } = await send('Target.getTargets');
const worker = await Page.attach(targetInfos.find((t) => t.url === `${base}/sw.js`).targetId);
await worker.js(`self.shown = []; ServiceWorkerRegistration.prototype.showNotification = async (title, more) => void self.shown.push({ title, ...more })`);

if (process.env.REAL) {
  await send('Page.navigate', { url: `${base}/security` }, page.session);
  await page.press('Turn on notifications here');
  // Google takes its time with a new browser.
  await page.until('it is on', `document.body.innerText.includes('(this one)')`, 45);
  await page.press('Try it');
  await worker.until('one through the real push service', `self.shown.some((n) => n.title === 'This is a test')`, 30);
  await page.shot('phone.png');
}

const workers = new Promise((done) => {
  page.on('ServiceWorker.workerRegistrationUpdated', ({ registrations }) => registrations[0] && done(registrations[0]));
});
await send('ServiceWorker.enable', {}, page.session);
const { registrationId } = await workers;
const told = { id: '1', title: 'Ali asks for access', body: 'root on web-01', about: 'request' };
await send('ServiceWorker.deliverPushMessage', { origin: base, registrationId, data: JSON.stringify(told) }, page.session);
await worker.until('the notification', `self.shown.some((n) => n.title === 'Ali asks for access' && n.body === 'root on web-01' && n.data.about === 'request')`);

const opened = await Page.open(`${base}/?about=request`);
await opened.until('it leads to the requests', `location.pathname === '/requests' && !location.search`);

if (process.env.REAL) {
  const signedIn = await Page.open(`${base}/security`);
  await signedIn.until('it is on after a reload', `document.body.innerText.includes('(this one)')`);
  await signedIn.js(`document.querySelector('[aria-label^="Your account"]').click()`);
  await signedIn.until('the menu', `[...document.querySelectorAll('[role=menuitem]')].some((m) => /sign out/i.test(m.innerText))`);
  await signedIn.js(`[...document.querySelectorAll('[role=menuitem]')].find((m) => /sign out/i.test(m.innerText)).click()`);
  await signedIn.until('signing out turns it off', `navigator.serviceWorker.ready.then((r) => r.pushManager.getSubscription()).then((s) => !s)`);
}

stop();
await pause(200);
await send('Page.navigate', { url: `${base}/accounts` }, page.session);
await page.until('its own page while PAMX is out of reach', `document.body.innerText.includes('cannot be reached')`);
over(0, 'ALL OK');
