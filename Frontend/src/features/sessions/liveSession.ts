import { sessionsService } from '@/services/sessions-services';

const POLL_MS = 1000;

const pause = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    const timer = window.setTimeout(resolve, ms);
    signal.addEventListener('abort', () => {
      window.clearTimeout(timer);
      resolve();
    });
  });

/**
 * Hands over the recording of a running session as it grows, from its beginning. Resolves when
 * the session has ended or the signal is given. `show` may take its time: the next part waits.
 */
export async function followSession(
  id: string,
  signal: AbortSignal,
  show: (text: string) => void | Promise<void>,
): Promise<void> {
  await sessionsService.watch(id);
  // The parts end anywhere, also inside a character.
  const decoder = new TextDecoder();
  let start = 0;
  while (!signal.aborted) {
    const part = await sessionsService.live(id, start, signal);
    if (part.data.byteLength) await show(decoder.decode(part.data, { stream: true }));
    if (part.state === 'ended') return;
    start = part.next;
    if (part.state === 'live') await pause(POLL_MS, signal);
  }
}
