import * as AsciinemaPlayer from 'asciinema-player';
import 'asciinema-player/dist/bundle/asciinema-player.css';
import type { LivePicture } from '@/features/sessions/hooks';

type Dispatch = (event: string, data?: unknown) => void;

const sizeOf = (text: string) => {
  const [cols, rows] = text.split('x').map(Number);
  return { cols, rows };
};

/** Draws an asciicast while it is still being written. */
export function liveTerminal(box: HTMLDivElement): LivePicture {
  let dispatch: Dispatch = () => {};
  let begin = () => {};
  const ready = new Promise<void>((resolve) => {
    begin = resolve;
  });
  // A function in place of a recording: the player lets it say what to draw.
  const source = (callbacks: { dispatch: Dispatch }) => {
    dispatch = callbacks.dispatch;
    return {
      play: () => {
        dispatch('play');
        dispatch('playing');
        begin();
      },
    };
  };
  const player = AsciinemaPlayer.create(source as never, box, {
    autoPlay: true,
    controls: false,
    fit: 'width',
    theme: 'asciinema',
    terminalFontSize: '13px',
  });

  let rest = '';
  let started = false;
  const line = (text: string) => {
    const entry = JSON.parse(text);
    if (!started) {
      started = true;
      dispatch('reset', { size: { cols: entry.width, rows: entry.height } });
    } else if (entry[1] === 'o') dispatch('output', entry[2]);
    else if (entry[1] === 'r') dispatch('resize', sizeOf(entry[2]));
  };
  return {
    show: async (text) => {
      await ready;
      const lines = (rest + text).split('\n');
      rest = lines.pop() ?? '';
      lines.filter(Boolean).forEach(line);
    },
    dispose: () => player.dispose(),
  };
}
