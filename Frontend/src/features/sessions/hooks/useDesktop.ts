import { useCallback, useEffect, useRef, useState } from 'react';
import { Guacamole, onMessage, type GuacClient } from '@/lib/guacamole';
import { sessionsService, type DesktopTicket } from '@/services/sessions-services';
import { errorMessage } from '@/utils/notifyApiError';
import { useDesktopTransfers } from './useDesktopTransfers';

const TUNNEL = '/api/v1/sessions/desktop';
/** Pixels from here on are drawn at double density by the browser itself. */
const DPI = 96;
const RESIZE_SETTLE_MS = 300;

export enum DesktopState {
  CONNECTING = 'connecting',
  OPEN = 'open',
  ENDED = 'ended',
}

const X11_CTRL = 0xffe3;
const X11_ALT = 0xffe9;
const X11_DELETE = 0xffff;

const query = (ticket: string, box: HTMLElement) =>
  new URLSearchParams({
    ticket,
    width: String(Math.round(box.clientWidth)),
    height: String(Math.round(box.clientHeight)),
    dpi: String(DPI),
  }).toString();

/** Shows the desktop inside `box` at the largest size that fits. */
function fit(client: GuacClient, box: HTMLElement) {
  const display = client.getDisplay();
  const [width, height] = [display.getWidth(), display.getHeight()];
  if (width && height) display.scale(Math.min(box.clientWidth / width, box.clientHeight / height, 1));
}

/** A live remote desktop drawn into the returned ref. The password stays on the server. */
export function useDesktop(accountId: string) {
  const box = useRef<HTMLDivElement>(null);
  const client = useRef<GuacClient | null>(null);
  const [state, setState] = useState(DesktopState.CONNECTING);
  const [reason, setReason] = useState('');
  /** From administrators, until the person puts them away. */
  const [messages, setMessages] = useState<string[]>([]);
  const [attempt, setAttempt] = useState(0);
  const transfers = useDesktopTransfers();
  const { attach } = transfers;

  useEffect(() => {
    const screen = box.current;
    if (!screen) return;
    let over = false;
    let cleanUp = () => {};
    setState(DesktopState.CONNECTING);
    setReason('');

    const end = (why: string) => {
      if (over) return;
      over = true;
      cleanUp();
      setReason(why);
      setState(DesktopState.ENDED);
    };

    const open = async () => {
      let ticket: DesktopTicket;
      try {
        ticket = await sessionsService.desktopTicket(accountId);
      } catch (e) {
        end(errorMessage(e));
        return;
      }
      if (over) return;

      const guac = new Guacamole.Client(new Guacamole.WebSocketTunnel(TUNNEL));
      client.current = guac;
      const display = guac.getDisplay();
      const element = display.getElement();
      screen.replaceChildren(element);
      display.onresize = () => fit(guac, screen);

      guac.onerror = (status) => end(status.message || 'The connection was lost.');
      guac.onstatechange = (next: number) => {
        if (next === Guacamole.Client.State.CONNECTED) setState(DesktopState.OPEN);
        if (next === Guacamole.Client.State.DISCONNECTED) end('The session has ended.');
      };

      onMessage(guac, (text) => setMessages((all) => [...all, text]));

      const detach = attach(guac, screen, ticket);

      const mouse = new Guacamole.Mouse(element);
      mouse.onEach(['mousedown', 'mousemove', 'mouseup'], (e) =>
        guac.sendMouseState((e as InstanceType<typeof Guacamole.Mouse.Event>).state, true),
      );
      display.oncursor = (canvas, x, y) => {
        // Without a cursor from the host, the browser's own arrow stays.
        mouse.setCursor(canvas, x, y);
      };
      display.showCursor(false);

      const keyboard = new Guacamole.Keyboard(screen);
      // false: the key is the desktop's, not the browser's.
      keyboard.onkeydown = (key: number) => {
        guac.sendKeyEvent(1, key);
        return false;
      };
      keyboard.onkeyup = (key: number) => guac.sendKeyEvent(0, key);
      const release = () => keyboard.reset();
      const focus = () => screen.focus();
      screen.addEventListener('blur', release);
      screen.addEventListener('mousedown', focus);
      focus();

      let settle = 0;
      const watcher = new ResizeObserver(() => {
        fit(guac, screen);
        window.clearTimeout(settle);
        settle = window.setTimeout(
          () => guac.sendSize(Math.round(screen.clientWidth), Math.round(screen.clientHeight)),
          RESIZE_SETTLE_MS,
        );
      });

      cleanUp = () => {
        window.clearTimeout(settle);
        detach();
        watcher.disconnect();
        screen.removeEventListener('blur', release);
        screen.removeEventListener('mousedown', focus);
        keyboard.onkeydown = null;
        keyboard.onkeyup = null;
        client.current = null;
        guac.disconnect();
      };
      guac.connect(query(ticket.ticket, screen));
      watcher.observe(screen);
    };
    void open();

    return () => {
      over = true;
      cleanUp();
    };
  }, [accountId, attempt, attach]);

  const sendCtrlAltDelete = useCallback(() => {
    for (const down of [1, 0] as const) {
      for (const key of [X11_CTRL, X11_ALT, X11_DELETE]) client.current?.sendKeyEvent(down, key);
    }
    box.current?.focus();
  }, []);

  return {
    box,
    state,
    reason,
    transfers,
    messages,
    dismiss: (index: number) => setMessages((all) => all.filter((_, i) => i !== index)),
    sendCtrlAltDelete,
    disconnect: () => client.current?.disconnect(),
    reconnect: () => setAttempt((n) => n + 1),
  };
}
