import { CaretRightOutlined, PauseOutlined } from '@ant-design/icons';
import { Alert, Slider, Spin } from 'antd';
import { useEffect, useRef, useState } from 'react';
import { Button } from '@/components';
import { Guacamole, type GuacRecording } from '@/lib/guacamole';
import { TypedKeys } from './TypedKeys';
import { useSessionRecording } from '@/features/sessions/hooks';
import { errorMessage } from '@/utils/notifyApiError';

const FIRST_PICTURE_MS = 1000;

const clock = (ms: number) => {
  const s = Math.floor(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
};

/** Plays a recorded remote desktop, fetched with the user's token, never by URL. */
export function DesktopPlayer({ sessionId, onVerified }: { sessionId: string; onVerified?: (ok: boolean) => void }) {
  const screen = useRef<HTMLDivElement>(null);
  const player = useRef<GuacRecording | null>(null);
  const recording = useSessionRecording(sessionId, true);
  const data = recording.data;
  const [playing, setPlaying] = useState(false);
  const [position, setPosition] = useState(0);
  const [duration, setDuration] = useState(0);
  const [broken, setBroken] = useState('');

  useEffect(() => {
    const box = screen.current;
    if (!data || !box) return;
    onVerified?.(data.verified);
    const rec = new Guacamole.SessionRecording(data.data as Blob);
    player.current = rec;
    const display = rec.getDisplay();
    box.replaceChildren(display.getElement());
    const fit = () => {
      if (display.getWidth()) display.scale(Math.min(box.clientWidth / display.getWidth(), 1));
    };
    display.onresize = fit;
    const watcher = new ResizeObserver(fit);
    watcher.observe(box);
    rec.onprogress = setDuration;
    rec.onplay = () => setPlaying(true);
    rec.onpause = () => setPlaying(false);
    rec.onseek = setPosition;
    rec.onerror = setBroken;
    // The first picture, instead of an empty box: it is drawn a moment after the start.
    rec.onload = () => rec.seek(Math.min(FIRST_PICTURE_MS, rec.getDuration()));
    return () => {
      watcher.disconnect();
      rec.pause();
      rec.abort();
      player.current = null;
    };
    // onVerified is a notification; re-running on its identity would rebuild the player.
  }, [data]);

  const toggle = () => {
    const rec = player.current;
    if (!rec) return;
    if (rec.isPlaying()) rec.pause();
    else if (rec.getPosition() >= rec.getDuration()) rec.seek(0, () => rec.play());
    else rec.play();
  };

  return (
    <>
      {recording.isLoading && <Spin />}
      {recording.isError && <Alert type="error" showIcon title={errorMessage(recording.error)} />}
      {broken && <Alert type="error" showIcon title={`This recording cannot be played: ${broken}`} />}
      {data?.incomplete && (
        <Alert
          type="warning"
          showIcon
          className="mb-2"
          title="Incomplete recording"
          description="The gateway node holding this session was lost. The replay ends at the last part that reached storage."
        />
      )}
      <div ref={screen} className="overflow-hidden bg-black" />
      {data && (
        <div className="mt-2 flex items-center gap-3">
          <Button
            variant="primary"
            size="small"
            icon={playing ? <PauseOutlined /> : <CaretRightOutlined />}
            aria-label={playing ? 'Pause' : 'Play'}
            disabled={!duration}
            onClick={toggle}
          />
          <Slider
            className="flex-1"
            min={0}
            max={Math.max(duration, 1)}
            value={Math.min(position, duration)}
            tooltip={{ formatter: (v) => clock(v ?? 0) }}
            onChange={(v) => {
              player.current?.pause();
              setPosition(v);
            }}
            onChangeComplete={(v) => player.current?.seek(v)}
          />
          <span className="text-xs tabular-nums">
            {clock(position)} / {clock(duration)}
          </span>
        </div>
      )}
      {data && (
        <TypedKeys
          recording={data.data as Blob}
          onPick={(ms) => {
            player.current?.pause();
            player.current?.seek(ms);
          }}
        />
      )}
    </>
  );
}

export default DesktopPlayer;
