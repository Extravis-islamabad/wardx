import type { LivePicture } from '@/features/sessions/hooks';
import { Guacamole, onMessage } from '@/lib/guacamole';
import { notify } from '@/utils/notify';

/** The longest to wait for a part to be drawn before asking for the next. */
const DRAWING_MS = 3000;

/** Draws a remote desktop from its recording while that is still being written. */
export function liveDesktop(box: HTMLDivElement): LivePicture {
  // A tunnel to nowhere: what is drawn is handed to it, what the client answers is dropped.
  const tunnel = new (Guacamole.Tunnel as unknown as new () => InstanceType<typeof Guacamole.WebSocketTunnel>)();
  tunnel.connect = () => {};
  tunnel.disconnect = () => {};
  tunnel.sendMessage = () => {};
  const client = new Guacamole.Client(tunnel);
  onMessage(client, (text) => notify.info(`Shown in the session: ${text}`));
  client.connect('');

  const display = client.getDisplay();
  box.replaceChildren(display.getElement());
  const fit = () => {
    if (display.getWidth()) display.scale(Math.min(box.clientWidth / display.getWidth(), 1));
  };
  display.onresize = fit;
  const watcher = new ResizeObserver(fit);
  watcher.observe(box);

  // Whole frames only: the display waits for a picture whose rest is still to come.
  let frame: [string, string[]][] = [];
  const parser = new Guacamole.Parser();
  parser.oninstruction = (opcode: string, args: unknown[]) => {
    frame.push([opcode, args as string[]]);
    if (opcode !== 'sync') return;
    frame.forEach(([name, given]) => tunnel.oninstruction?.(name, given));
    frame = [];
  };
  return {
    show: (text) => {
      parser.receive(text);
      // Not faster than it can be drawn: a long session is caught up with bit by bit.
      return new Promise<void>((resolve) => {
        display.flush(() => resolve());
        window.setTimeout(resolve, DRAWING_MS);
      });
    },
    dispose: () => {
      watcher.disconnect();
      client.disconnect();
      box.replaceChildren();
    },
  };
}
