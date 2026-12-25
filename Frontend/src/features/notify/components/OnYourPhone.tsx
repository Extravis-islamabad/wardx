import { isAxiosError } from 'axios';
import { Popconfirm } from 'antd';
import { useSyncExternalStore } from 'react';
import { Button, SectionCard, Text } from '@/components';
import { useAuth } from '@/context/AuthContext';
import { useDevices, useRemoveDevice, useTestDevice, useTurnOnPush } from '@/features/notify/hooks';
import { installOffer, isInstalled, PushSupport, pushSupport, thisDeviceId } from '@/lib/thisDevice';
import { fromNow } from '@/utils/format';
import { notify } from '@/utils/notify';

const WHY_NOT: Partial<Record<PushSupport, string>> = {
  [PushSupport.NEEDS_HTTPS]: 'Notifications need PAMX at an address with https://. Ask your administrator.',
  [PushSupport.NEEDS_HOME_SCREEN]: 'On an iPhone or iPad, add PAMX to the home screen first and open it from there.',
  [PushSupport.NO]: 'This browser cannot show notifications of web sites.',
};

/** PAMX as an app on the person's phone, and where their notifications appear. */
export function OnYourPhone() {
  const { user } = useAuth();
  const devices = useDevices();
  const canInstall = useSyncExternalStore(installOffer.subscribe, installOffer.available);
  const { mutateAsync: turnOn, isPending: turningOn } = useTurnOnPush();
  const { mutateAsync: remove } = useRemoveDevice();
  const { mutateAsync: test, isPending: testing } = useTestDevice();
  const support = pushSupport();
  const here = thisDeviceId();
  const isOn = !!devices.data?.some((d) => d.id === here);

  const start = async () => {
    try {
      await turnOn(user?.id ?? '');
      notify.success('Notifications are on. Send yourself one to try');
    } catch (e) {
      // What the API refused is shown already.
      if (!isAxiosError(e)) notify.error(e instanceof Error ? e.message : 'Notifications could not be turned on');
    }
  };

  return (
    <SectionCard title="On your phone" loading={devices.isLoading} className="max-w-3xl">
      <Text variant="caption">
        Open this page on your phone to use PAMX like an app there: approve requests, take a password, and be told at once
        when something waits for you.
      </Text>
      {!isInstalled() && !canInstall && (
        <p className="mb-0 mt-2 text-xs">
          To install it: open your browser’s menu and choose “Install app” or “Add to Home Screen” (on an iPhone it is under
          Share).
        </p>
      )}
      {!isOn && support !== PushSupport.YES && <p className="mb-0 mt-2 text-xs">{WHY_NOT[support]}</p>}
      <div className="mt-3 flex flex-wrap gap-2">
        {canInstall && (
          <Button variant="admin" onClick={() => void installOffer.accept()}>
            Install PAMX here
          </Button>
        )}
        {!isOn && support === PushSupport.YES && (
          <Button variant="primary" loading={turningOn} onClick={() => void start()}>
            Turn on notifications here
          </Button>
        )}
      </div>
      <div className="mt-3">
        {devices.data?.map((d) => (
          <div
            key={d.id}
            className="mb-2 flex flex-wrap items-center justify-between gap-2 rounded border border-(--border) px-3 py-2"
          >
            <div>
              {d.name}
              {d.id === here && ' (this one)'}
              <div className="text-xs opacity-65">
                {d.last_sent_at ? `last notification ${fromNow(d.last_sent_at)}` : 'no notification yet'}
              </div>
              {d.last_problem && <div className="text-xs text-(--error)">{d.last_problem}</div>}
            </div>
            <div className="flex gap-2">
              <Button
                variant="admin"
                size="small"
                disabled={testing}
                onClick={() =>
                  void test(d.id).then(
                    () => notify.success('Sent. It should appear in a moment'),
                    () => undefined,
                  )
                }
              >
                Try it
              </Button>
              <Popconfirm
                title={`No more notifications on ${d.name}?`}
                okText="Turn off"
                onConfirm={() => remove(d.id).catch(() => undefined)}
              >
                <span>
                  <Button variant="admin" size="small">
                    Turn off
                  </Button>
                </span>
              </Popconfirm>
            </div>
          </div>
        ))}
      </div>
    </SectionCard>
  );
}

export default OnYourPhone;
