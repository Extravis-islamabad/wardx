import { Alert, Badge, Input, Spin, Typography } from 'antd';
import { useState } from 'react';
import { Button } from '@/components';
import { SCREEN_MODES, SessionMode } from '@/constants/enums/sessions';
import { LiveState, useLiveSession, useMessageSession } from '@/features/sessions/hooks';
import type { GatewaySession } from '@/services/sessions-services';
import { notify } from '@/utils/notify';
import { liveDesktop } from './liveDesktop';
import { liveTerminal } from './liveTerminal';

/** A running session as the person in it sees it, a few seconds later. */
export function LiveSession({ session, canMessage }: { session: GatewaySession; canMessage: boolean }) {
  const desktop = SCREEN_MODES.includes(session.mode);
  const { box, state, problem } = useLiveSession(session.id, desktop ? liveDesktop : liveTerminal);
  const { mutateAsync: send, isPending } = useMessageSession();
  const [text, setText] = useState('');
  const live = state === LiveState.LIVE;

  const onSend = async () => {
    if (!text.trim()) return;
    try {
      notify.success((await send({ id: session.id, text })).message ?? 'Sent');
      setText('');
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <>
      <div className="mb-2 flex items-center gap-2">
        {state === LiveState.LOADING && <Spin size="small" />}
        {live && <Badge status="processing" text="Live" />}
        <Typography.Text type="secondary">
          A few seconds behind. That you watch is in the activity log; {session.username} is not told.
        </Typography.Text>
      </div>
      {state === LiveState.ENDED && (
        <Alert type="info" showIcon className="mb-2" title="The session has ended. Open it again to replay it." />
      )}
      {state === LiveState.FAILED && <Alert type="error" showIcon className="mb-2" title={problem} />}
      <div ref={box} className="overflow-hidden bg-black" />
      {canMessage && session.mode !== SessionMode.EXEC && (
        <div className="mt-3 flex gap-2">
          <Input
            aria-label="Message"
            maxLength={500}
            placeholder={`Message to ${session.username}, shown in the session with your name`}
            disabled={!live}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onPressEnter={() => void onSend()}
          />
          <Button variant="primary" loading={isPending} disabled={!live || !text.trim()} onClick={() => void onSend()}>
            Send
          </Button>
        </div>
      )}
    </>
  );
}

export default LiveSession;
