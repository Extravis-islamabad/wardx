import { Select, Space, Switch, Tooltip, Typography, type TablePaginationConfig, type TableProps } from 'antd';
import { Button, DataTable, StatusTag } from '@/components';
import { AuthSource } from '@/constants/enums/auth';
import { DisabledReason } from '@/constants/enums/identity';
import { PERMISSIONS } from '@/constants/enums/permissions';
import { StatusVariant } from '@/constants/enums/status';
import { roleChoice, roleChoiceOptions } from '@/features/identity/roleChoice';
import { tableStateProps } from '@/lib/tableStateProps';
import type { User } from '@/services/auth-services';
import { fmtTime, isFuture } from '@/utils/format';
import { useRoles, type useUsers } from '@/features/identity/hooks';

interface UsersTableProps {
  query: ReturnType<typeof useUsers>;
  pagination: TablePaginationConfig;
  /** `choice` is a `roleChoice` value. */
  onChangeRole: (user: User, choice: string) => void;
  /** Only for people PAMX keeps itself; the others' comes from where they sign in. */
  onChangeEmail: (user: User, email: string | null) => void;
  onToggleActive: (user: User, isActive: boolean) => void;
  onResetMfa: (user: User) => void;
  /** Grant (true) or revoke (false) break-glass access. */
  onEmergency: (user: User, grant: boolean) => void;
  /** The signed-in user's id: nobody grants break-glass to themselves. */
  selfId?: string;
  canGrantEmergency: boolean;
}

/** Why a user can't be granted break-glass, or null when they can. */
const emergencyBlocker = (u: User, selfId?: string): string | null => {
  if (u.id === selfId) return 'Nobody grants emergency access to themselves';
  if (u.auth_source !== AuthSource.LOCAL)
    return 'Only users with a PAMX password can hold emergency access (it must work without other systems)';
  if (!u.is_active) return 'The user is disabled';
  if (!u.mfa_enabled) return 'The user must enrol in MFA first';
  return null;
};

export function UsersTable({
  query,
  pagination,
  onChangeRole,
  onChangeEmail,
  onToggleActive,
  onResetMfa,
  onEmergency,
  selfId,
  canGrantEmergency,
}: UsersTableProps) {
  const roles = useRoles();
  const roleOptions = roleChoiceOptions(roles.data);
  const columns: TableProps<User>['columns'] = [
    {
      title: 'Username',
      key: 'username',
      render: (_, u) => (
        <Space size={4}>
          {u?.username}
          {u?.auth_source === AuthSource.LDAP && <StatusTag label="directory" variant={StatusVariant.PRIMARY} />}
          {u?.auth_source === AuthSource.SSO && <StatusTag label="single sign-on" variant={StatusVariant.PRIMARY} />}
        </Space>
      ),
    },
    { title: 'Name', dataIndex: 'full_name', key: 'full_name', render: (v: string | null) => v ?? '—' },
    {
      title: 'E-mail',
      key: 'email',
      render: (_, u) =>
        u.auth_source === AuthSource.LOCAL ? (
          <Typography.Text
            editable={{
              text: u.email ?? '',
              tooltip: 'Change the e-mail address',
              onChange: (v) => v.trim() !== (u.email ?? '') && onChangeEmail(u, v.trim() || null),
            }}
          >
            {u.email ?? '—'}
          </Typography.Text>
        ) : (
          (u.email ?? '—')
        ),
    },
    {
      title: 'Role',
      key: 'role',
      render: (_, u) => (
        <Select
          size="small"
          className="w-44"
          aria-label="Role"
          value={roles.data ? roleChoice(u) : (u.custom_role_name ?? u.role)}
          options={roleOptions}
          onChange={(choice) => onChangeRole(u, choice)}
        />
      ),
    },
    {
      title: 'Active',
      key: 'is_active',
      render: (_, u) => (
        <Space size={4}>
          <Switch
            size="small"
            aria-label="Active"
            checked={u?.is_active}
            onChange={(isActive) => onToggleActive(u, isActive)}
          />
          {u?.disabled_reason === DisabledReason.DIRECTORY_SYNC && (
            <StatusTag label="left directory" variant={StatusVariant.WARNING} />
          )}
        </Space>
      ),
    },
    {
      title: 'Last login',
      key: 'last_login_at',
      render: (_, u) => (
        <Space size={4}>
          {fmtTime(u?.last_login_at)}
          {u?.locked_until && isFuture(u.locked_until) && <StatusTag label="locked" variant={StatusVariant.DANGER} />}
        </Space>
      ),
    },
    {
      title: 'Emergency access',
      key: 'emergency',
      render: (_, u) => {
        const holds = u?.direct_permissions?.includes(PERMISSIONS.ACCESS_EMERGENCY);
        if (holds)
          return (
            <Space size={4}>
              <StatusTag label="holder" variant={StatusVariant.DANGER} />
              {canGrantEmergency && (
                <Button variant="admin" size="small" onClick={() => onEmergency(u, false)}>
                  Revoke
                </Button>
              )}
            </Space>
          );
        if (!canGrantEmergency) return '—';
        const blocker = emergencyBlocker(u, selfId);
        return (
          <Tooltip title={blocker ?? 'Reveal any credential in an emergency (audited and alerted)'}>
            <span>
              <Button variant="admin" size="small" disabled={!!blocker} onClick={() => onEmergency(u, true)}>
                Grant
              </Button>
            </span>
          </Tooltip>
        );
      },
    },
    {
      title: 'MFA',
      key: 'mfa',
      width: 70,
      render: (_, u) => (u?.mfa_enabled ? <StatusTag label="on" variant={StatusVariant.SUCCESS} /> : '—'),
    },
    {
      title: '',
      key: 'actions',
      width: 110,
      render: (_, u) => (
        <Button variant="admin" size="small" onClick={() => onResetMfa(u)}>
          Reset MFA
        </Button>
      ),
    },
  ];

  return (
    <DataTable<User>
      rowKey="id"
      {...tableStateProps(query, "Couldn't load users")}
      dataSource={query?.data?.data}
      pagination={pagination}
      columns={columns}
    />
  );
}

export default UsersTable;
