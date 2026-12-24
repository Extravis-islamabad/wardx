import { SwapOutlined } from '@ant-design/icons';
import { Alert, Result, Spin } from 'antd';
import { useState } from 'react';
import { Button } from '@/components';
import { Transfer } from '@/constants/enums/sessions';
import { DesktopState, useDesktop } from '@/features/sessions/hooks';
import { TransferPanel } from './TransferPanel';

/** The remote desktop, filling its parent under a thin bar with what a browser cannot send. */
interface DesktopScreenProps {
  accountId: string;
  title: string;
  /** A web site instead of a desktop: it signs in first, and has no use for Ctrl+Alt+Del. */
  web?: boolean;
}

export function DesktopScreen({ accountId, title, web }: DesktopScreenProps) {
  const { box, state, reason, transfers, messages, dismiss, sendCtrlAltDelete, disconnect, reconnect } = useDesktop(accountId);
  const [panel, setPanel] = useState(false);
  const open = state === DesktopState.OPEN;

  return (
    <div className="flex h-dvh flex-col">
      <header
        className="flex flex-wrap items-center gap-2 px-3 py-1.5"
        style={{ background: 'var(--nav-background)', color: 'var(--nav-item-color)' }}
      >
        <strong className="mr-auto truncate">{title}</strong>
        {open && <span className="text-xs">This session is recorded</span>}
        {open && transfers.allowed.size > 0 && (
          <Button variant="admin" size="small" icon={<SwapOutlined />} onClick={() => setPanel((p) => !p)}>
            Transfer
          </Button>
        )}
        {!web && (
          <Button variant="admin" size="small" disabled={!open} onClick={sendCtrlAltDelete}>
            Ctrl + Alt + Del
          </Button>
        )}
        <Button
          variant="admin"
          size="small"
          disabled={!open}
          onClick={() => void box.current?.requestFullscreen().catch(() => undefined)}
        >
          Full screen
        </Button>
        <Button variant="danger" size="small" disabled={!open} onClick={disconnect}>
          Disconnect
        </Button>
      </header>
      {messages.map((message, i) => (
        <Alert
          key={`${i}-${message}`}
          banner
          type="warning"
          title={`Message from ${message}`}
          closable={{ onClose: () => dismiss(i) }}
        />
      ))}
      <div className="relative min-h-0 flex-1 overflow-hidden bg-black">
        <div
          ref={box}
          tabIndex={0}
          role="application"
          aria-label={title}
          className="flex h-full w-full items-center justify-center overflow-hidden outline-none"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            if (transfers.allowed.has(Transfer.UPLOAD)) transfers.upload(Array.from(e.dataTransfer.files));
          }}
        />
        {state === DesktopState.CONNECTING && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 text-white">
            <Spin size="large" />
            {web && <span>Signing in…</span>}
          </div>
        )}
        {state === DesktopState.ENDED && (
          <div
            className="absolute inset-0 flex items-center justify-center"
            style={{ background: 'var(--background)' }}
          >
            <Result
              status="info"
              title="Session closed"
              subTitle={reason}
              extra={
                <Button variant="primary" onClick={reconnect}>
                  Connect again
                </Button>
              }
            />
          </div>
        )}
        <TransferPanel open={panel && open} onClose={() => setPanel(false)} transfers={transfers} />
      </div>
    </div>
  );
}

export default DesktopScreen;
