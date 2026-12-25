import { useState } from 'react';
import { ConfirmModal } from '@/components';
import { SCREEN_PROTOCOLS } from '@/constants/enums/inventory';
import { desktopPath } from '@/constants/enums/routes';
import { PERMISSIONS } from '@/constants/enums/permissions';
import { useAuth } from '@/context/AuthContext';
import { EmergencyRevealModal, RequestAccessModal, RevealModal } from '@/features/access/components';
import { AccountLockModal } from '@/features/extra-locks/components';
import { AccountFieldsModal, AccountFilesModal, AccountFormModal, PersonalEntryModal, SetSecretModal } from '@/features/inventory/components';
import { useDeleteAccount, useDeletePersonalEntry } from '@/features/inventory/hooks';
import { AccountRotationDrawer } from '@/features/rotation/components';
import { ConnectModal } from '@/features/sessions/components';
import { useGatewayInfo } from '@/features/sessions/hooks';
import { saveRdpFile } from '@/features/sessions/rdpFile';
import { sessionsService } from '@/services/sessions-services';
import type { Checkout } from '@/services/access-services';
import type { Account } from '@/services/inventory-services';
import { notify } from '@/utils/notify';

interface Options {
  /** Current rows, so an open rotation drawer shows fresh data. */
  accounts?: Account[];
  /** Where a new account goes unless the user picks another folder. */
  folderId?: string | null;
  onDeleted?: () => void;
}

/** What can be done with an account, shared by the vault list and the account page. */
export function useAccountDialogs({ accounts, folderId, onDeleted }: Options = {}) {
  const { canAccess } = useAuth();
  const canManage = canAccess({ permission: PERMISSIONS.ACCOUNTS_MANAGE });
  const canBreakGlass = canAccess({ permission: PERMISSIONS.ACCESS_EMERGENCY });
  const [breakGlass, setBreakGlass] = useState<{ account: Account | null } | null>(null);
  const [form, setForm] = useState<{ account: Account | null } | null>(null);
  const [settingSecret, setSettingSecret] = useState<Account | null>(null);
  const [detailing, setDetailing] = useState<Account | null>(null);
  const [locking, setLocking] = useState<Account | null>(null);
  const [accessing, setAccessing] = useState<Account | null>(null);
  const [revealing, setRevealing] = useState<Checkout | null>(null);
  const [connecting, setConnecting] = useState<Account | null>(null);
  const [deleting, setDeleting] = useState<Account | null>(null);
  const [rotationOf, setRotationOf] = useState<Account | null>(null);
  const [filesOf, setFilesOf] = useState<{ account: Account; canManage: boolean } | null>(null);
  const [personal, setPersonal] = useState<{ account: Account | null } | null>(null);
  const gateway = useGatewayInfo(canAccess({ permission: PERMISSIONS.ACCESS_USE }));
  const { mutateAsync: removeAccount } = useDeleteAccount();
  const { mutateAsync: removePersonal } = useDeletePersonalEntry();

  const dialogs = (
    <>
      <AccountRotationDrawer
        account={accounts?.find((a) => a.id === rotationOf?.id) ?? rotationOf}
        canManage={canManage}
        onClose={() => setRotationOf(null)}
      />
      {canManage && (
        <AccountFormModal
          open={form !== null}
          account={form?.account}
          folderId={folderId}
          onClose={() => setForm(null)}
        />
      )}
      <PersonalEntryModal open={personal !== null} account={personal?.account} onClose={() => setPersonal(null)} />
      <SetSecretModal account={settingSecret} onClose={() => setSettingSecret(null)} />
      <AccountFieldsModal account={detailing} onClose={() => setDetailing(null)} />
      <AccountLockModal account={locking} onClose={() => setLocking(null)} />
      {filesOf && <AccountFilesModal {...filesOf} onClose={() => setFilesOf(null)} />}
      <RequestAccessModal account={accessing} onClose={() => setAccessing(null)} onCheckedOut={setRevealing} />
      <RevealModal checkout={revealing} onClose={() => setRevealing(null)} />
      {canBreakGlass && (
        <EmergencyRevealModal
          open={breakGlass !== null}
          account={breakGlass?.account ?? null}
          onClose={() => setBreakGlass(null)}
        />
      )}
      {connecting && <ConnectModal account={connecting} onClose={() => setConnecting(null)} />}
      <ConfirmModal
        open={deleting !== null}
        danger
        title="Delete credential and its stored secrets?"
        confirmLabel="Delete"
        onCancel={() => setDeleting(null)}
        onConfirm={async () => {
          if (!deleting) return;
          try {
            await (deleting.personal ? removePersonal : removeAccount)(deleting.id);
            notify.success('Credential deleted');
            setDeleting(null);
            onDeleted?.();
          } catch {
            // apiClient's interceptor already toasted the failure.
          }
        }}
      />
    </>
  );

  return {
    canManage,
    canBreakGlass,
    dialogs,
    addAccount: () => setForm({ account: null }),
    addPersonal: () => setPersonal({ account: null }),
    breakGlassAny: () => setBreakGlass({ account: null }),
    actions: {
      onAccess: setAccessing,
      onConnect: (a: Account) => {
        if (a.target && SCREEN_PROTOCOLS.includes(a.target.protocol)) window.open(desktopPath(a.id), '_blank', 'noopener');
        else setConnecting(a);
      },
      onRdpClient: gateway.data?.rdp_client
        ? async (a: Account) => {
            try {
              saveRdpFile(await sessionsService.rdpClient(a.id), `${a.username}-${a.target?.name}`);
              notify.success('Open the downloaded file within two minutes. It works once.');
            } catch {
              // apiClient's interceptor already toasted the failure.
            }
          }
        : undefined,
      onRotation: setRotationOf,
      onFiles: (account: Account, manage: boolean) => setFilesOf({ account, canManage: manage }),
      onSetSecret: canManage ? setSettingSecret : undefined,
      onDetails: canManage ? setDetailing : undefined,
      onExtraLock: canManage ? setLocking : undefined,
      onEdit: canManage ? (a: Account) => setForm({ account: a }) : undefined,
      onDelete: canManage ? setDeleting : undefined,
      onEditPersonal: (a: Account) => setPersonal({ account: a }),
      onDeletePersonal: setDeleting,
      onEmergency: canBreakGlass ? (a: Account) => setBreakGlass({ account: a }) : undefined,
    },
  };
}
