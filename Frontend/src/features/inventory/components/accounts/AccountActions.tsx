import { MoreOutlined } from '@ant-design/icons';
import { Dropdown, Space, Tooltip, type MenuProps } from 'antd';
import { Button } from '@/components';
import { Protocol, SCREEN_PROTOCOLS } from '@/constants/enums/inventory';
import { SafePermission } from '@/constants/enums/safes';
import type { Account } from '@/services/inventory-services';

type Handler = (_account: Account) => void;

/** Handlers left out hide their action (the user may not do it anywhere). */
export interface AccountActionHandlers {
  onAccess: Handler;
  onConnect: Handler;
  /** Opens a remote desktop in the person's own RDP client. */
  onRdpClient?: Handler;
  onRotation: Handler;
  onFiles: (_account: Account, _canManage: boolean) => void;
  onSetSecret?: Handler;
  onDetails?: Handler;
  onExtraLock?: Handler;
  onEdit?: Handler;
  onDelete?: Handler;
  onEmergency?: Handler;
  onEditPersonal: Handler;
  onDeletePersonal: Handler;
}

interface AccountActionsProps extends AccountActionHandlers {
  account: Account;
  /** The caller's permissions on the account's folder; unknown keeps everything enabled. */
  permissions?: string[];
}

export function AccountActions({
  account,
  permissions,
  onAccess,
  onConnect,
  onRdpClient,
  onRotation,
  onFiles,
  onSetSecret,
  onDetails,
  onExtraLock,
  onEdit,
  onDelete,
  onEmergency,
  onEditPersonal,
  onDeletePersonal,
}: AccountActionsProps) {
  const holds = (...any: SafePermission[]) => !permissions || any.some((p) => permissions.includes(p));
  const screen = !!account.target && !account.personal && SCREEN_PROTOCOLS.includes(account.target.protocol);
  const managed = holds(SafePermission.MANAGE_ACCOUNTS);
  const opens = account.has_secret && !account.extra_lock && holds(SafePermission.USE, SafePermission.RETRIEVE);
  let connectHint = 'Connect through the gateway; the password is never shown';
  if (screen) connectHint = 'Opens in a new tab, already signed in; the password is never shown';
  if (account.extra_lock) connectHint = 'PAMX cannot connect with an extra lock. Get access and sign in yourself';
  const extra: { key: string; label: string; run?: Handler; danger?: boolean; disabled?: boolean }[] = [
    ...(account.personal
      ? [{ key: 'personal', label: 'Edit', run: managed ? onEditPersonal : undefined }]
      : [
          {
            key: 'rdp',
            label: 'Open in Remote Desktop app',
            run: account.target?.protocol === Protocol.RDP ? onRdpClient : undefined,
            disabled: !opens,
          },
          { key: 'rotation', label: 'Rotation and verify', run: onRotation },
          { key: 'secret', label: 'Store password or key', run: managed ? onSetSecret : undefined },
          { key: 'details', label: 'Template and details', run: managed ? onDetails : undefined },
          {
            key: 'extra-lock',
            label: account.extra_lock ? 'Take the extra lock off' : 'Put an extra lock on',
            run: managed ? onExtraLock : undefined,
            disabled: !account.has_secret,
          },
          { key: 'edit', label: 'Edit or move', run: managed ? onEdit : undefined },
        ]),
    { key: 'files', label: 'Files', run: (a) => onFiles(a, account.personal || (managed && !!onDetails)) },
    { key: 'emergency', label: 'Emergency access', run: onEmergency, danger: true, disabled: !account.has_secret || !!account.extra_lock },
    { key: 'delete', label: 'Delete', run: managed ? (account.personal ? onDeletePersonal : onDelete) : undefined, danger: true },
  ];
  const items: MenuProps['items'] = extra
    .filter((x) => x.run)
    .map(({ key, label, danger, disabled }) => ({ key, label, danger, disabled }));

  return (
    <Space size={4}>
      {account.target && (account.target.protocol === Protocol.SSH || screen) && (
        <Tooltip
          title={connectHint}
        >
          <Button
            variant="primary"
            size="small"
            disabled={!opens}
            onClick={() => onConnect(account)}
          >
            Open session
          </Button>
        </Tooltip>
      )}
      <Button
        variant="admin"
        size="small"
        disabled={!account.has_secret || !holds(SafePermission.RETRIEVE)}
        onClick={() => onAccess(account)}
      >
        {account.requires_approval ? 'Ask for access' : 'Get access'}
      </Button>
      {items.length > 0 && <Dropdown
        trigger={['click']}
        menu={{ items, onClick: ({ key }) => extra.find((x) => x.key === key)?.run?.(account) }}
      >
        <Button
          variant="admin"
          size="small"
          icon={<MoreOutlined />}
          aria-label={`More actions for ${account.username} on ${account.target?.name}`}
        />
      </Dropdown>}
    </Space>
  );
}

export default AccountActions;
