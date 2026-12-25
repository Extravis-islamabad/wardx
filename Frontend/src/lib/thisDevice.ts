/** PAMX as an app on this phone or computer: installing it, and its notifications. */
import { pushService } from '@/services/push-services';

/** Which of the person's devices this browser is, and whose. */
const STORED = 'pamx.push';

interface Stored {
  user: string;
  device: string;
}

function read(): Stored | null {
  try {
    return JSON.parse(localStorage.getItem(STORED) ?? 'null') as Stored | null;
  } catch {
    return null;
  }
}

function write(value: Stored | null) {
  try {
    if (value) localStorage.setItem(STORED, JSON.stringify(value));
    else localStorage.removeItem(STORED);
  } catch {
    // Without storage the switch only shows "off" after a reload.
  }
}

export const thisDeviceId = () => read()?.device ?? null;

/** Installed and opened from the home screen, or in a browser tab. */
export const isInstalled = () =>
  window.matchMedia('(display-mode: standalone)').matches || (navigator as { standalone?: boolean }).standalone === true;

const isApple = () => /iPhone|iPad/.test(navigator.userAgent) || (/Mac/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);

export enum PushSupport {
  YES = 'yes',
  NEEDS_HTTPS = 'needs-https',
  /** Safari on iPhones gives them only to apps on the home screen. */
  NEEDS_HOME_SCREEN = 'needs-home-screen',
  NO = 'no',
}

export function pushSupport(): PushSupport {
  if (window.location.protocol !== 'https:') return PushSupport.NEEDS_HTTPS;
  if ('PushManager' in window && 'serviceWorker' in navigator && 'Notification' in window) return PushSupport.YES;
  return isApple() && !isInstalled() ? PushSupport.NEEDS_HOME_SCREEN : PushSupport.NO;
}

function deviceName(): string {
  const a = navigator.userAgent;
  const browser = /Edg/.test(a) ? 'Edge' : /Firefox/.test(a) ? 'Firefox' : /SamsungBrowser/.test(a) ? 'Samsung Internet' : /Chrome|CriOS/.test(a) ? 'Chrome' : 'Safari';
  const system = /Android/.test(a) ? 'Android' : isApple() ? (/iPhone/.test(a) ? 'iPhone' : 'iPad') : /Windows/.test(a) ? 'Windows' : /Mac/.test(a) ? 'Mac' : 'Linux';
  return `${browser} on ${system}`;
}

/** Called from a click, or the browser refuses to ask. */
export async function turnOnPush(user: string): Promise<void> {
  if ((await Notification.requestPermission()) !== 'granted') {
    throw new Error('Your browser does not allow notifications from PAMX. Allow them in its settings for this site');
  }
  const registration = await navigator.serviceWorker.ready;
  const key = await pushService.key();
  const bytes = Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));
  // One made with another key (another PAMX was here) would make the browser refuse.
  await (await registration.pushManager.getSubscription())?.unsubscribe();
  const made = (await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes })).toJSON();
  const device = await pushService.add({
    name: deviceName(),
    endpoint: made.endpoint ?? '',
    p256dh: made.keys?.p256dh ?? '',
    auth: made.keys?.auth ?? '',
    console_url: window.location.origin,
  });
  write({ user, device: device.id });
}

/** The browser's side only: PAMX notices with the next message. */
async function forget(): Promise<void> {
  write(null);
  const registration = await navigator.serviceWorker?.getRegistration();
  await (await registration?.pushManager?.getSubscription())?.unsubscribe();
}

export async function turnOffPush(): Promise<void> {
  const device = thisDeviceId();
  if (!device) return;
  await forget();
  await pushService.remove(device);
}

/** Somebody else signed in here: the notifications of the one before must not appear any more. */
export async function onlyForUser(user: string): Promise<void> {
  const stored = read();
  if (stored && stored.user !== user) await forget();
}

// ── Installing ──

interface InstallPrompt extends Event {
  prompt(): Promise<unknown>;
}

let offered: InstallPrompt | null = null;
const listeners = new Set<() => void>();
const offer = (event: InstallPrompt | null) => {
  offered = event;
  listeners.forEach((l) => l());
};

export function prepareThisDevice() {
  if (!('serviceWorker' in navigator)) return;
  window.addEventListener('beforeinstallprompt', (event) => {
    event.preventDefault();
    offer(event as InstallPrompt);
  });
  window.addEventListener('appinstalled', () => offer(null));
  // Only what is built has it; a development server would get in its own way.
  if (import.meta.env.PROD) void navigator.serviceWorker.register('/sw.js').catch(() => undefined);
}

export const installOffer = {
  subscribe(listener: () => void) {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
  /** Whether the browser can install it from a button right now. */
  available: () => offered !== null,
  async accept() {
    const prompt = offered;
    offer(null);
    await prompt?.prompt();
  },
};
