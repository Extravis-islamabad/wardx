import { Space, Tooltip, type TableProps } from 'antd';
import { Button, DataTable, StatusTag } from '@/components';
import { StatusVariant } from '@/constants/enums/status';
import type { useSsoProviders } from '@/features/identity/hooks';
import { SSO_KIND_LABEL } from '@/features/identity/schemas/ssoSchema';
import { tableStateProps } from '@/lib/tableStateProps';
import type { SsoProvider } from '@/services/identity-services';
import { fmtTime, fromNow } from '@/utils/format';

interface SsoProvidersTableProps {
  query: ReturnType<typeof useSsoProviders>;
  testing: string | null;
  onTest: (provider: SsoProvider) => void;
  onEdit: (provider: SsoProvider) => void;
  onDelete: (provider: SsoProvider) => void;
}

const rules = (p: SsoProvider) => [
  p.role_mappings.length ? `Groups with a role: ${p.role_mappings.length}` : 'No groups with a role',
  p.default_role ? `Everyone else: ${p.default_role}` : 'Everyone else is refused',
  p.mfa_done ? 'Second factor at the provider' : 'Second factor in PAMX',
];

export function SsoProvidersTable({ query, testing, onTest, onEdit, onDelete }: SsoProvidersTableProps) {
  const columns: TableProps<SsoProvider>['columns'] = [
    {
      title: 'Provider',
      key: 'name',
      render: (_, p) => (
        <>
          <Space size={6}>
            {p.name}
            {!p.enabled && <StatusTag label="Off" />}
          </Space>
          <div className="max-w-72 text-xs break-all whitespace-normal opacity-65">
            {SSO_KIND_LABEL[p.kind]} · {p.issuer.replace('https://', '')}
          </div>
        </>
      ),
    },
    { title: 'Rules', key: 'rules', render: (_, p) => rules(p).map((line) => <div key={line}>{line}</div>) },
    { title: 'People', dataIndex: 'people', key: 'people', width: 90 },
    {
      title: 'Last refusal',
      key: 'problem',
      render: (_, p) =>
        p.last_problem ? (
          <div className="flex w-60 items-start gap-1.5 text-xs whitespace-normal">
            <StatusTag label="Refused" variant={StatusVariant.DANGER} />
            <Tooltip title={fmtTime(p.last_problem_at)}>
              <span>
                {p.last_problem} ({fromNow(p.last_problem_at)})
              </span>
            </Tooltip>
          </div>
        ) : (
          'None'
        ),
    },
    {
      title: '',
      key: 'actions',
      width: 200,
      render: (_, p) => (
        <Space size={4}>
          <Button variant="admin" size="small" loading={testing === p.id} onClick={() => onTest(p)}>
            Test
          </Button>
          <Button variant="admin" size="small" onClick={() => onEdit(p)}>
            Edit
          </Button>
          <Button variant="admin" size="small" onClick={() => onDelete(p)}>
            Remove
          </Button>
        </Space>
      ),
    },
  ];
  return (
    <DataTable<SsoProvider>
      rowKey="id"
      {...tableStateProps(query, "Couldn't load the identity providers")}
      dataSource={query.data}
      pagination={false}
      columns={columns}
      locale={{ emptyText: 'No identity provider yet. People sign in with a PAMX or directory password.' }}
      scroll={{ x: 'max-content' }}
    />
  );
}

export default SsoProvidersTable;
