export enum SessionStatus {
  ACTIVE = 'active',
  CLOSED = 'closed',
  TERMINATED = 'terminated',
  FAILED = 'failed',
}

export enum SessionMode {
  SHELL = 'shell',
  EXEC = 'exec',
  /** A remote desktop in the browser. */
  DESKTOP = 'desktop',
  /** A web site in a browser on the server. */
  WEB = 'web',
}

/** Sessions recorded as a picture, not as text. */
export const SCREEN_MODES: readonly string[] = [SessionMode.DESKTOP, SessionMode.WEB];

/** What may cross between a remote desktop and the person's own computer. */
export enum Transfer {
  PASTE = 'paste',
  COPY = 'copy',
  UPLOAD = 'upload',
  DOWNLOAD = 'download',
}

export enum CommandVerdict {
  ALLOWED = 'allowed',
  BLOCKED = 'blocked',
}

/** Response header the recording endpoint sets once the cast matches its stored hash. */
export const LIVE_NEXT_HEADER = 'x-wardx-live-next';
export const LIVE_STATE_HEADER = 'x-wardx-live-state';
export const RECORDING_VERIFIED_HEADER = 'x-wardx-recording-verified';
/** Cut off by a lost gateway node: replays up to the last stored chunk (HA_DR.md §5.1). */
export const RECORDING_INCOMPLETE_HEADER = 'x-wardx-recording-incomplete';
export const RECORDING_ENCRYPTED_HEADER = 'x-wardx-recording-encrypted';
