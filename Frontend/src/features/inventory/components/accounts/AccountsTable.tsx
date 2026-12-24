import { Space, Typography, type TablePaginationConfig, type TableProps } from 'antd';
import { Link } from 'react-router-dom';
import { DataTable, StatusTag } from '@/components';
import { platformLabel } from '@/constants/enums/inventory';
import { accountPath, vaultFolderPath } from '@/constants/enums/routes';
import { StatusVariant } from '@/constants/enums/status';
import { tableStateProps } from '@/lib/tableStateProps';
import type { Account } from '@/services/inventory-services';
import type { useAccounts } from '@/features/inventory/hooks';
import { AccountActions, type AccountActionHandlers } from './AccountActions';
import { AccountHealth } from './AccountHealth';
import { StarButton } from './StarButton';

interface AccountsTableProps {
  query: ReturnType<typeof useAccounts>;
  pagination: TablePaginationConfig;
  actions: AccountActionHandlers;
  /** The caller's permissions per folder id. */
  folderPermissions: Record<string, string[]>;
  emptyText?: string;
}

export function AccountsTable({ query, pagination, actions, folderPermissions, emptyText }: AccountsTableProps) {
  const columns: TableProps<Account>['columns'] = [
    { title: '', key: 'star', width: 36, render: (_, a) => <StarButton account={a} /> },
    {
      title: 'Credential',
      key: 'username',
      render: (_, a) => (
        <>
          <Link to={accountPath(a.id)} className="font-semibold whitespace-nowrap">
            {a.username}
          </Link>
          <div>
            {a.target?.name} <Typography.Text type="secondary">{a.target?.address}</Typography.Text>
          </div>
        </>
      ),
    },
    {
      title: 'Folder',
      key: 'folder',
      render: (_, a) => (a.safe ? <Link to={vaultFolderPath(a.safe.id)}>{a.safe.name}</Link> : '—'),
    },
    { title: 'Platform', key: 'platform', render: (_, a) => (a.personal ? 'Personal' : platformLabel(a.target?.platform)) },
    {
      title: 'Access',
      key: 'policy',
      render: (_, a) => (
        <Space size={4} wrap>
          {a.requires_approval && <StatusTag label="needs approval" variant={StatusVariant.WARNING} />}
          {a.exclusive_checkout && <StatusTag label="one at a time" variant={StatusVariant.OUTLINE} />}
          {a.active_checkouts > 0 && <StatusTag label={`${a.active_checkouts} in use`} variant={StatusVariant.INFO} />}
        </Space>
      ),
    },
    { title: 'Health', key: 'health', render: (_, a) => <AccountHealth account={a} /> },
    {
      title: '',
      key: 'actions',
      width: 230,
      align: 'right',
      render: (_, a) => <AccountActions account={a} permissions={folderPermissions[a.safe?.id]} {...actions} />,
    },
  ];

  return (
    <DataTable<Account>
      rowKey="id"
      {...tableStateProps(query, "Couldn't load credentials")}
      dataSource={query?.data?.data}
      pagination={pagination}
      columns={columns}
      scroll={{ x: 'max-content' }}
      locale={{ emptyText }}
    />
  );
}

export default AccountsTable;
