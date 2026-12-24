import { Input, Segmented, Select, Space, Tooltip, type TableProps } from 'antd';
import { useState } from 'react';
import { Button, DataTable, StatusTag } from '@/components';
import { platformLabel } from '@/constants/enums/inventory';
import { StatusVariant } from '@/constants/enums/status';
import { useFindings, useSetFindingsStatus } from '@/features/discovery/hooks';
import { usePagination } from '@/hooks';
import { tableStateProps } from '@/lib/tableStateProps';
import type { Finding, FindingKind, FindingStatus, Source } from '@/services/discovery-services';
import { fmtTime, fromNow } from '@/utils/format';
import { ImportFindingsModal } from './ImportFindingsModal';

const STATUSES: { value: FindingStatus; label: string }[] = [
  { value: 'new', label: 'New' },
  { value: 'imported', label: 'In PAMX' },
  { value: 'ignored', label: 'Ignored' },
];
const KINDS: { value: FindingKind; label: string }[] = [
  { value: 'target', label: 'Systems' },
  { value: 'account', label: 'Credentials' },
];

/** What the scans found, to bring in or to ignore. */
export function FindingsTable({ sources }: { sources: Source[] | undefined }) {
  const { page, page_size, setPage, paginationFor } = usePagination();
  const [status, setStatus] = useState<FindingStatus>('new');
  const [kind, setKind] = useState<FindingKind>();
  const [sourceId, setSourceId] = useState<string>();
  const [search, setSearch] = useState('');
  const [chosen, setChosen] = useState<Finding[]>([]);
  const [importing, setImporting] = useState(false);
  const { mutateAsync: mark, isPending } = useSetFindingsStatus();
  const query = useFindings({ page, page_size, status, kind, source_id: sourceId, search: search || undefined });

  /** Another cut of the list starts from its first page with nothing chosen. */
  const cut = (change: () => void) => {
    change();
    setPage(1);
    setChosen([]);
  };
  const markAs = async (next: 'new' | 'ignored') => {
    try {
      await mark({ ids: chosen.map((f) => f.id), status: next });
      setChosen([]);
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  const columns: TableProps<Finding>['columns'] = [
    {
      title: 'Found',
      key: 'what',
      render: (_, f) => (
        <>
          <Space size={6}>
            <span className="font-mono">{f.username || f.address}</span>
            {f.privileged && <StatusTag label="Privileged" variant={StatusVariant.WARNING} />}
            {f.gone && (
              <Tooltip title="The last scan did not see it">
                <StatusTag label="Gone" variant={StatusVariant.NEUTRAL} />
              </Tooltip>
            )}
          </Space>
          {f.detail && <div className="text-xs opacity-65">{f.detail}</div>}
        </>
      ),
    },
    {
      title: 'Where',
      key: 'where',
      render: (_, f) => (f.kind === 'account' ? (f.target_name ?? f.address) : `Port ${f.port}`),
    },
    { title: 'Platform', key: 'platform', render: (_, f) => platformLabel(f.platform) },
    { title: 'Source', dataIndex: 'source_name' },
    {
      title: 'Last seen',
      key: 'seen',
      render: (_, f) => <Tooltip title={fmtTime(f.last_seen_at)}>{fromNow(f.last_seen_at)}</Tooltip>,
    },
  ];

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Segmented value={status} options={STATUSES} onChange={(v) => cut(() => setStatus(v))} />
        <Select
          allowClear
          className="w-36"
          aria-label="Kind"
          placeholder="Everything"
          value={kind}
          options={KINDS}
          onChange={(v) => cut(() => setKind(v))}
        />
        <Select
          allowClear
          className="w-48"
          aria-label="Source"
          placeholder="Every source"
          value={sourceId}
          options={sources?.map((s) => ({ value: s.id, label: s.name }))}
          onChange={(v) => cut(() => setSourceId(v))}
        />
        <Input.Search
          allowClear
          className="!w-56"
          placeholder="Name or address"
          onSearch={(v) => cut(() => setSearch(v))}
        />
        <div className="ml-auto flex gap-2">
          {status === 'new' && (
            <Button variant="admin" disabled={!chosen.length} loading={isPending} onClick={() => markAs('ignored')}>
              Ignore
            </Button>
          )}
          {status === 'ignored' && (
            <Button variant="admin" disabled={!chosen.length} loading={isPending} onClick={() => markAs('new')}>
              Stop ignoring
            </Button>
          )}
          {status !== 'imported' && (
            <Button variant="primary" disabled={!chosen.length} onClick={() => setImporting(true)}>
              {chosen.length ? `Import ${chosen.length}` : 'Import'}
            </Button>
          )}
        </div>
      </div>
      <DataTable<Finding>
        rowKey="id"
        {...tableStateProps(query, "Couldn't load what was found")}
        dataSource={query.data?.data}
        pagination={paginationFor(query.data?.total)}
        columns={columns}
        rowSelection={
          status === 'imported'
            ? undefined
            : {
                selectedRowKeys: chosen.map((f) => f.id),
                preserveSelectedRowKeys: true,
                onChange: (_, rows) => setChosen(rows),
              }
        }
        locale={{
          emptyText: sources?.length ? 'Nothing here.' : 'Add a source on the Sources tab, and what it finds shows here.',
        }}
        scroll={{ x: 'max-content' }}
      />
      <ImportFindingsModal
        open={importing}
        findings={chosen}
        onClose={() => setImporting(false)}
        onDone={() => {
          setImporting(false);
          setChosen([]);
        }}
      />
    </>
  );
}

export default FindingsTable;
