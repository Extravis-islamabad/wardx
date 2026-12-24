const LAST_RELOAD = 'pamx.reloaded-at';
const ONCE_PER_MS = 60_000;

/**
 * After a deployment an open tab still asks for the page files of the old version, which are
 * gone. The tab loads itself again, into the page being opened; at most once a minute, so a
 * file that is really missing shows its error instead of a reload loop.
 */
export function reloadOnNewVersion() {
  window.addEventListener('vite:preloadError', () => {
    try {
      const now = Date.now();
      if (now - Number(sessionStorage.getItem(LAST_RELOAD)) < ONCE_PER_MS) return;
      sessionStorage.setItem(LAST_RELOAD, String(now));
    } catch {
      return; // no storage, no way to stop a loop
    }
    window.location.reload();
  });
}
