/** Clipboard and files of a live remote desktop. What is allowed is enforced by the gateway. */
import { Transfer } from '@/constants/enums/sessions';
import { Guacamole, type GuacClient } from '@/lib/guacamole';
import { copyText } from '@/utils/copyText';
import { saveBlob } from '@/utils/saveBlob';

const TEXT = 'text/plain';
const SUCCESS = 0;
const X11_CTRL = 0xffe3;
const X11_V = 0x76;
/** Meta and Super, left and right: a Mac's Command key arrives as one of them. */
const X11_COMMAND = [0xffe7, 0xffe8, 0xffeb, 0xffec];
const LISTING = 'application/vnd.glyptodon.guacamole.stream-index+json';
const LISTING_WAIT_MS = 10_000;
export const DRIVE_ROOT = '/';

type InputStream = InstanceType<typeof Guacamole.InputStream>;
type DriveObject = InstanceType<typeof Guacamole.Object>;

export interface DriveEntry {
  path: string;
  name: string;
  folder: boolean;
}

export interface FileJob {
  id: number;
  name: string;
  upload: boolean;
  /** 0 to 100; null while the size is not known. */
  percent: number | null;
  state: 'going' | 'done' | 'failed';
}

interface Listener {
  onRemoteText: (text: string, copied: boolean) => void;
  onDriveReady: () => void;
  onJob: (job: FileJob) => void;
}

export interface DesktopTransfers {
  sendText: (text: string) => void;
  upload: (file: File) => void;
  download: (entry: DriveEntry) => void;
  list: (path: string) => Promise<DriveEntry[]>;
  cleanUp: () => void;
}

const baseName = (path: string) => path.split('/').pop() || path;
let jobs = 0;

export function attachTransfers(
  guac: GuacClient,
  screen: HTMLElement,
  allowed: ReadonlySet<Transfer>,
  listener: Listener,
): DesktopTransfers {
  let drive: DriveObject | null = null;
  // The browser's text goes over only when it may be newer than the desktop's own: it cannot have
  // changed while this window kept the focus. Otherwise a copy made inside the desktop would be
  // replaced by an older text on the way to its paste.
  let mayBeNew = true;
  let lastLocal: string | null = null;
  // The desktop already has Ctrl down while the person holds it; it must stay down after.
  let ctrlHeld = false;

  const sendText = (text: string) => {
    const writer = new Guacamole.StringWriter(guac.createClipboardStream(TEXT));
    writer.sendText(text);
    writer.sendEnd();
    lastLocal = text;
    mayBeNew = false;
  };

  // ── Pasting: only when the person presses Ctrl+V, never on its own ──

  const isShortcut = (e: KeyboardEvent, ...keys: string[]) =>
    (e.ctrlKey || e.metaKey) && !e.altKey && keys.includes(e.key.toLowerCase());

  const onKeyDown = (e: KeyboardEvent) => {
    if (!screen.contains(e.target as Node)) return;
    if (isShortcut(e, 'c', 'x')) mayBeNew = false;
    if (!allowed.has(Transfer.PASTE) || !isShortcut(e, 'v')) return;
    // Kept from the desktop until its clipboard is filled; the browser answers with `paste`.
    e.stopPropagation();
    if (e.repeat) e.preventDefault();
    ctrlHeld = e.ctrlKey;
  };
  const onPaste = (e: ClipboardEvent) => {
    if (!screen.contains(e.target as Node) && document.activeElement !== screen) return;
    if (!allowed.has(Transfer.PASTE)) return;
    e.preventDefault();
    const text = e.clipboardData?.getData(TEXT) ?? '';
    if (text && mayBeNew && text !== lastLocal) sendText(text);
    if (!ctrlHeld) {
      for (const key of X11_COMMAND) guac.sendKeyEvent(0, key);
      guac.sendKeyEvent(1, X11_CTRL);
    }
    guac.sendKeyEvent(1, X11_V);
    guac.sendKeyEvent(0, X11_V);
    if (!ctrlHeld) guac.sendKeyEvent(0, X11_CTRL);
    ctrlHeld = false;
  };
  const onFocus = () => {
    mayBeNew = true;
  };
  document.addEventListener('keydown', onKeyDown, true);
  document.addEventListener('paste', onPaste, true);
  window.addEventListener('focus', onFocus);

  guac.onclipboard = (stream: InputStream) => {
    const reader = new Guacamole.StringReader(stream);
    let text = '';
    reader.ontext = (part: string) => {
      text += part;
      stream.sendAck('OK', SUCCESS);
    };
    reader.onend = () => {
      if (!allowed.has(Transfer.COPY)) return;
      mayBeNew = false;
      void copyText(text).then((copied) => {
        if (copied) lastLocal = text;
        listener.onRemoteText(text, copied);
      });
    };
    stream.sendAck('OK', SUCCESS);
  };

  // ── Files ──

  const receive = (stream: InputStream, mimetype: string, path: string) => {
    const job: FileJob = { id: ++jobs, name: baseName(path), upload: false, percent: null, state: 'going' };
    listener.onJob(job);
    const reader = new Guacamole.BlobReader(stream, mimetype);
    reader.onend = () => {
      saveBlob(reader.getBlob(), job.name);
      listener.onJob({ ...job, state: 'done' });
    };
    stream.sendAck('Ready', SUCCESS);
  };

  guac.onfilesystem = (object: DriveObject) => {
    drive = object;
    listener.onDriveReady();
  };

  const list = (path: string) =>
    new Promise<DriveEntry[]>((resolve, reject) => {
      if (!drive) {
        reject(new Error('The drive is not there yet.'));
        return;
      }
      const wait = window.setTimeout(() => reject(new Error('The desktop did not answer.')), LISTING_WAIT_MS);
      drive.requestInputStream(path, (stream: InputStream, mimetype: string) => {
        if (mimetype !== LISTING) {
          stream.sendAck('Not a folder', 0x0100);
          return;
        }
        const reader = new Guacamole.JSONReader(stream);
        reader.onprogress = () => stream.sendAck('OK', SUCCESS);
        reader.onend = () => {
          window.clearTimeout(wait);
          const found = Object.entries(reader.getJSON() as Record<string, string>).map(([full, type]) => ({
            path: full,
            name: baseName(full),
            folder: type === LISTING,
          }));
          resolve(found.sort((a, b) => Number(b.folder) - Number(a.folder) || a.name.localeCompare(b.name)));
        };
        stream.sendAck('Ready', SUCCESS);
      });
    });

  const upload = (file: File) => {
    let job: FileJob = { id: ++jobs, name: file.name, upload: true, percent: 0, state: 'going' };
    const tell = (change: Partial<FileJob>) => {
      job = { ...job, ...change };
      listener.onJob(job);
    };
    tell({});
    const writer = new Guacamole.BlobWriter(guac.createFileStream(file.type || 'application/octet-stream', file.name));
    writer.onack = (status) => {
      if (status.isError() && job.state === 'going') tell({ state: 'failed' });
    };
    writer.onerror = () => tell({ state: 'failed' });
    writer.onprogress = (_, offset) => {
      const percent = Math.min(100, Math.floor((offset / Math.max(1, file.size)) * 100));
      if (percent !== job.percent) tell({ percent });
    };
    writer.oncomplete = () => {
      writer.sendEnd();
      tell({ state: 'done', percent: 100 });
    };
    writer.sendBlob(file);
  };

  return {
    sendText,
    upload,
    download: (entry) =>
      drive?.requestInputStream(entry.path, (stream: InputStream, mimetype: string) =>
        receive(stream, mimetype, entry.path),
      ),
    list,
    cleanUp: () => {
      document.removeEventListener('keydown', onKeyDown, true);
      document.removeEventListener('paste', onPaste, true);
      window.removeEventListener('focus', onFocus);
      guac.onclipboard = null;
      guac.onfilesystem = null;
    },
  };
}
