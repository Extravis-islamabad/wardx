/* PAMX on phones: shows notifications, and a page of its own while PAMX cannot be reached.
   It keeps nothing else, so neither answers of the API nor old versions of the console stay
   on the device. */
const CACHE = 'pamx-offline-1';
const OFFLINE = '/offline.html';

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.add(new Request(OFFLINE, { cache: 'reload' }))));
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      for (const name of await caches.keys()) if (name !== CACHE) await caches.delete(name);
      await self.clients.claim();
    })(),
  );
});

self.addEventListener('fetch', (event) => {
  if (event.request.mode !== 'navigate') return;
  event.respondWith(fetch(event.request).catch(() => caches.match(OFFLINE)));
});

self.addEventListener('push', (event) => {
  let told = {};
  try {
    told = event.data.json();
  } catch {
    // Browsers insist on something being shown.
  }
  event.waitUntil(
    self.registration.showNotification(told.title || 'Something in PAMX needs your attention', {
      body: told.body || '',
      // The same one sent again replaces the first, without a sound.
      tag: told.id || 'pamx',
      icon: '/icons/192.png',
      badge: '/icons/badge.png',
      data: { about: told.about || '' },
    }),
  );
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const address = `/?about=${encodeURIComponent(event.notification.data?.about ?? '')}`;
  event.waitUntil(
    (async () => {
      const open = await self.clients.matchAll({ type: 'window' });
      // Not over a remote desktop somebody is working in.
      const page = open.find((w) => !new URL(w.url).pathname.startsWith('/desktop/'));
      if (!page) return self.clients.openWindow(address);
      await page.focus();
      page.postMessage({ about: event.notification.data?.about ?? '' });
    })(),
  );
});
