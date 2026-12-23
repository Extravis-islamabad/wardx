import { MoreOutlined } from '@ant-design/icons';
import { Dropdown, Space, Tooltip, type MenuProps } from 'antd';
import { Button } from '@/components';
import { Protocol } from '@/constants/enums/inventory';
import { SafePermission } from '@/constants/enums/safes';
import type { Account } from '@/services/inventory-services';

type Handler = (_account: Account) => void;

/** Handlers left out hide their action (the user may not do it anywhere). */
export interface AccountActionHandlers {
  onAccess: Handler;
  onConnect: Handler;
  onRotation: Handler;
  onSetSecret?: Handler;
  onDetails?: Handler;
  onEdit?: Handler;
  onDelete?: Handler;
  onEmergency?: Handler;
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
  onRotation,
  onSetSecret,
  onDetails,
  onEdit,
  onDelete,
  onEmergency,
}: AccountActionsProps) {
  const holds = (...any: SafePermission[]) => !permissions || any.some((p) => permissions.includes(p));
  const managed = holds(SafePermission.MANAGE_ACCOUNTS);
  const extra: { key: string; label: string; run?: Handler; danger?: boolean; disabled?: boolean }[] = [
    { key: 'rotation', label: 'Rotation and verify', run: onRotation },
    { key: 'secret', label: 'Set secret', run: managed ? onSetSecret : undefined },
    { key: 'details', label: 'Template and details', run: managed ? onDetails : undefined },
    { key: 'edit', label: 'Edit or move', run: managed ? onEdit : undefined },
    { key: 'emergency', label: 'Break glass', run: onEmergency, danger: true, disabled: !account.has_secret },
    { key: 'delete', label: 'Delete', run: managed ? onDelete : undefined, danger: true },
  ];
  const items: MenuProps['items'] = extra
    .filter((x) => x.run)
    .map(({ key, label, danger, disabled }) => ({ key, label, danger, disabled }));

  return (
    <Space size={4}>
      {(account.target?.protocol === Protocol.SSH || account.target?.protocol === Protocol.RDP) && (
        <Tooltip
          title={
            account.target.protocol === Protocol.RDP
              ? 'Open the desktop in a new tab; the password is never shown'
              : 'Connect through the gateway; the password is never shown'
          }
        >
          <Button
            variant="primary"
            size="small"
            disabled={!account.has_secret || !holds(SafePermission.USE, SafePermission.RETRIEVE)}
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
        {account.requires_approval ? 'Ask for access' : 'Check out'}
      </Button>
      <Dropdown
        trigger={['click']}
        menu={{ items, onClick: ({ key }) => extra.find((x) => x.key === key)?.run?.(account) }}
      >
        <Button
          variant="admin"
          size="small"
          icon={<MoreOutlined />}
          aria-label={`More actions for ${account.username} on ${account.target?.name}`}
        />
      </Dropdown>
    </Space>
  );
}

export default AccountActions;
