import { Popconfirm } from 'antd';
import { Button, SectionCard, Text } from '@/components';
import { useConnectedApps, useDisconnectApp } from '@/features/auth/hooks';
import { fmtTime, fromNow } from '@/utils/format';
import { notify } from '@/utils/notify';

const KINDS = { browser: 'Browser extension', desktop: 'Desktop client' };

/** The browser extensions and desktop clients the signed-in person connected. */
export function ConnectedApps() {
  const apps = useConnectedApps();
  const { mutateAsync: disconnect } = useDisconnectApp();

  return (
    <SectionCard title="Connected apps" loading={apps.isLoading} className="max-w-3xl">
      <Text variant="caption">
        Browser extensions and desktop clients that use PAMX in your name. They stay connected when you sign out here;
        disconnect the ones you do not know or no longer use.
      </Text>
      <p className="mb-0 mt-2 text-xs">
        <a href="/downloads/PAMX.exe" download>
          Get the desktop client
        </a>{' '}
        for Windows: desktops in tabs and terminals, one double-click away. Nothing to install, just start it.
      </p>
      <p className="mb-0 mt-1 text-xs">
        <a href="/downloads/pamx-browser-extension.zip" download>
          Get the browser extension
        </a>{' '}
        for Chrome and Edge: unpack it, open the browser’s Extensions page, turn on Developer mode and choose “Load
        unpacked”.
      </p>
      <div className="mt-3">
        {apps.data?.map((a) => (
          <div
            key={a.id}
            className="mb-2 flex items-center justify-between gap-2 rounded border border-(--border) px-3 py-2"
          >
            <div>
              {a.name}
              <div className="text-xs opacity-65">
                {KINDS[a.kind]} · connected {fmtTime(a.created_at)} · used {fromNow(a.last_used_at)}
                {a.last_ip && ` from ${a.last_ip}`}
              </div>
            </div>
            <Popconfirm
              title={`Disconnect ${a.name}?`}
              okText="Disconnect"
              okButtonProps={{ danger: true }}
              onConfirm={() =>
                disconnect(a.id).then(
                  () => notify.success(`${a.name} is disconnected`),
                  () => undefined,
                )
              }
            >
              <span>
                <Button variant="admin" size="small">
                  Disconnect
                </Button>
              </span>
            </Popconfirm>
          </div>
        ))}
        {apps.data?.length === 0 && <span className="text-xs opacity-65">No apps connected</span>}
      </div>
    </SectionCard>
  );
}

export default ConnectedApps;
