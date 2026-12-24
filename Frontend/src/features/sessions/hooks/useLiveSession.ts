import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState, type RefObject } from 'react';
import { sessionsService } from '@/services/sessions-services';
import { errorMessage } from '@/utils/notifyApiError';
import { followSession } from '@/features/sessions/liveSession';
import { sessionsKeys } from './sessionsKeys';

export enum LiveState {
  LOADING = 'loading',
  LIVE = 'live',
  ENDED = 'ended',
  FAILED = 'failed',
}

export interface LivePicture {
  /** More of the recording. */
  show: (text: string) => void | Promise<void>;
  dispose: () => void;
}

/** Follows a running session with whatever `draw` puts into the returned box. */
export function useLiveSession(
  sessionId: string,
  draw: (box: HTMLDivElement) => LivePicture,
): { box: RefObject<HTMLDivElement>; state: LiveState; problem: string } {
  const qc = useQueryClient();
  const box = useRef<HTMLDivElement>(null);
  const [state, setState] = useState(LiveState.LOADING);
  const [problem, setProblem] = useState('');

  useEffect(() => {
    if (!box.current) return;
    const stop = new AbortController();
    const picture = draw(box.current);
    setState(LiveState.LOADING);
    followSession(sessionId, stop.signal, async (text) => {
      if (stop.signal.aborted) return;
      await picture.show(text);
      setState(LiveState.LIVE);
    }).then(
      () => {
        if (stop.signal.aborted) return;
        setState(LiveState.ENDED);
        void qc.invalidateQueries({ queryKey: sessionsKeys.listAll() });
      },
      (e) => {
        if (stop.signal.aborted) return;
        setProblem(errorMessage(e));
        setState(LiveState.FAILED);
      },
    );
    return () => {
      stop.abort();
      picture.dispose();
    };
    // `draw` is a constant of the module that uses this.
  }, [sessionId]);

  return { box, state, problem };
}

export function useMessageSession() {
  return useMutation({
    mutationFn: ({ id, text }: { id: string; text: string }) => sessionsService.message(id, text),
  });
}
