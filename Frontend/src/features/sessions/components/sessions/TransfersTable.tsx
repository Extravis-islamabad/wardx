import { Table, Typography, type TableProps } from 'antd';
import { StatusTag } from '@/components';
import { Transfer } from '@/constants/enums/sessions';
import { StatusVariant } from '@/constants/enums/status';
import { useSessionTransfers } from '@/features/sessions/hooks';
import type { SessionTransfer } from '@/services/sessions-services';
import { fmtBytes } from '@/utils/format';

const WORDS: Record<Transfer, string> = {
  [Transfer.PASTE]: 'Text into the desktop',
  [Transfer.COPY]: 'Text out of the desktop',
  [Transfer.UPLOAD]: 'File into the desktop',
  [Transfer.DOWNLOAD]: 'File out of the desktop',
};

const columns: TableProps<SessionTransfer>['columns'] = [
  { title: 'At', dataIndex: 'offset_seconds', key: 'offset', width: 90, render: (s: number) => `+${s.toFixed(1)}s` },
  { title: 'What', dataIndex: 'action', key: 'action', render: (a: Transfer) => WORDS[a] ?? a },
  {
    title: 'File',
    dataIndex: 'file_name',
    key: 'file',
    render: (name: string | null, t) =>
      name ? (
        <>
          <div>{name}</div>
          {t.sha256 && (
            <Typography.Text code copyable ellipsis className="max-w-64 text-xs">
              {t.sha256}
            </Typography.Text>
          )}
        </>
      ) : (
        '—'
      ),
  },
  { title: 'Size', dataIndex: 'size_bytes', key: 'size', width: 100, render: fmtBytes },
  {
    title: '',
    dataIndex: 'completed',
    key: 'completed',
    width: 110,
    render: (done: boolean) => (
      <StatusTag label={done ? 'completed' : 'cut off'} variant={done ? StatusVariant.SUCCESS : StatusVariant.WARNING} />
    ),
  },
];

/** The texts and files that crossed a remote desktop session; never their contents. */
export function TransfersTable({ sessionId, live }: { sessionId: string; live: boolean }) {
  const transfers = useSessionTransfers(sessionId, live);
  return (
    <Table<SessionTransfer>
      size="small"
      rowKey="id"
      loading={transfers.isLoading}
      dataSource={transfers.data}
      pagination={false}
      columns={columns}
      locale={{ emptyText: 'No text or file crossed this session' }}
    />
  );
}

export default TransfersTable;
