import { Alert, Switch } from 'antd';
import { useEffect, useState } from 'react';
import { Button, FormField, ModalFooter } from '@/components';
import { Transfer } from '@/constants/enums/sessions';
import { useSafeDesktop, useSaveSafeDesktop } from '@/features/safes/hooks';
import { notify } from '@/utils/notify';

const CHOICES: { key: Transfer; label: string; hint: string }[] = [
  { key: Transfer.PASTE, label: 'Paste into the desktop', hint: "Text from the person's computer, when they press Ctrl + V" },
  { key: Transfer.COPY, label: 'Copy out of the desktop', hint: "Text copied in the desktop reaches the person's computer" },
  { key: Transfer.UPLOAD, label: 'Upload files', hint: 'Onto the drive “Files on PAMX”, emptied after the session' },
  { key: Transfer.DOWNLOAD, label: 'Download files', hint: 'From that drive to the person’s computer' },
];

/** What may cross between this folder's remote desktops and people's own computers. */
export function SafeDesktopTab({ safeId, canEdit }: { safeId: string; canEdit: boolean }) {
  const { data } = useSafeDesktop(safeId);
  const { mutateAsync: save, isPending } = useSaveSafeDesktop(safeId);
  const [chosen, setChosen] = useState<Transfer[]>([]);
  const [keys, setKeys] = useState(false);
  useEffect(() => {
    if (!data) return;
    setChosen(data.desktop_transfers);
    setKeys(data.desktop_keys);
  }, [data]);

  const submit = async () => {
    try {
      await save({ desktop_transfers: chosen, desktop_keys: keys });
      notify.success('Remote desktop settings saved');
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <>
      <Alert
        className="!mb-3"
        type="info"
        showIcon
        title="Everything is off until you allow it. Each text and file is audited with its size; contents are not kept. Applies to sessions opened from now on."
      />
      <div className="grid grid-cols-1 gap-x-4 md:grid-cols-2">
        {CHOICES.map(({ key, label, hint }) => {
          const missing = !!data && !data.available.includes(key);
          return (
            <FormField
              key={key}
              label={label}
              htmlFor={`sdt-${key}`}
              hint={missing ? 'This server is not set up for it' : hint}
            >
              <Switch
                id={`sdt-${key}`}
                checked={chosen.includes(key)}
                disabled={!canEdit}
                onChange={(on) => setChosen((c) => (on ? [...c, key] : c.filter((k) => k !== key)))}
              />
            </FormField>
          );
        })}
        <FormField
          label="Record the keys typed"
          htmlFor="sdt-keys"
          hint="Readable next to the replay, also for web sites. Passwords typed on the remote screen are among them, so the person is told at the start."
        >
          <Switch id="sdt-keys" checked={keys} disabled={!canEdit} onChange={setKeys} />
        </FormField>
      </div>
      {canEdit && (
        <ModalFooter>
          <Button variant="primary" size="small" loading={isPending} onClick={() => void submit()}>
            Save
          </Button>
        </ModalFooter>
      )}
    </>
  );
}

export default SafeDesktopTab;
