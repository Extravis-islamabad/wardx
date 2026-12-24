/** The keys kept in a desktop recording (Guacamole's `key` instructions), as lines of text. */

export interface TypedLine {
  /** Milliseconds from the start of the replay. */
  at: number;
  text: string;
}

const PAUSE_MS = 5000;
const KEY = /(?:^|;)3\.key,\d+\.(\d+),1\.([01]),\d+\.(\d+)(?=;)/g;
const FIRST_PICTURE = /(?:^|;)4\.sync,\d+\.(\d+)/;

const NAMED: Record<number, string> = {
  0xff08: 'Backspace', 0xff09: 'Tab', 0xff0d: 'Enter', 0xff8d: 'Enter', 0xff1b: 'Esc', 0xffff: 'Delete',
  0xff50: 'Home', 0xff51: 'Left', 0xff52: 'Up', 0xff53: 'Right', 0xff54: 'Down', 0xff55: 'Page up',
  0xff56: 'Page down', 0xff57: 'End', 0xff63: 'Insert', 0xff61: 'Print', 0xff67: 'Menu',
};
/** Held to change what another key does. Shift is not named: the key itself already differs. */
const HELD: Record<number, string> = {
  0xffe3: 'Ctrl', 0xffe4: 'Ctrl', 0xffe9: 'Alt', 0xffea: 'Alt', 0xffe7: 'Win', 0xffe8: 'Win', 0xffeb: 'Win', 0xffec: 'Win',
};
/** Shift, Caps Lock, Num Lock, AltGr and dead keys: nothing by themselves. */
const isSilent = (k: number) => (k >= 0xffe1 && k <= 0xffee) || k === 0xff7f || k === 0xfe03 || (k >= 0xfe50 && k <= 0xfe6f);

function character(k: number): string | null {
  if ((k >= 0x20 && k <= 0x7e) || (k >= 0xa0 && k <= 0xff)) return String.fromCharCode(k);
  if (k >= 0x01000100 && k <= 0x0110ffff) return String.fromCodePoint(k - 0x01000000);
  if (k >= 0xffaa && k <= 0xffb9) return String.fromCharCode(k - 0xff80); // the number pad
  return null;
}

const nameOf = (k: number) =>
  NAMED[k] ?? (k >= 0xffbe && k <= 0xffd5 ? `F${k - 0xffbe + 1}` : (character(k) ?? `0x${k.toString(16)}`));

/** Lines end with Enter, or when nothing was typed for a while. */
export function typedLines(recording: string): TypedLine[] {
  const start = Number(FIRST_PICTURE.exec(recording)?.[1] ?? 0);
  const held = new Set<string>();
  const lines: TypedLine[] = [];
  let line: TypedLine | null = null;
  let last = 0;
  for (const [, sym, pressed, time] of recording.matchAll(KEY)) {
    const key = Number(sym);
    const at = Math.max(0, Number(time) - start);
    const modifier = HELD[key];
    if (modifier) {
      if (pressed === '1') held.add(modifier);
      else held.delete(modifier);
      continue;
    }
    if (pressed === '0' || isSilent(key)) continue;
    if (!line || at - last > PAUSE_MS) lines.push((line = { at, text: '' }));
    last = at;
    const plain = character(key);
    // Ctrl + Alt is how browsers on Windows report AltGr, which types a character.
    const altGr = held.has('Ctrl') && held.has('Alt') && plain !== null && !/[a-z0-9]/i.test(plain);
    line.text += plain !== null && (held.size === 0 || altGr) ? plain : `[${[...held, nameOf(key)].join('+')}]`;
    if (nameOf(key) === 'Enter' && held.size === 0) line = null;
  }
  return lines;
}
