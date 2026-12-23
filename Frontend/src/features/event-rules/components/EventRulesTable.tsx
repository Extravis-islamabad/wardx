import { Space, Tag, Tooltip, type TableProps } from 'antd';
import { Button, DataTable, StatusTag } from '@/components';
import { StatusVariant } from '@/constants/enums/status';
import { useTestWebhook, type useEventRules } from '@/features/event-rules/hooks';
import { eventLabel } from '@/features/event-rules/schemas/eventRuleSchemas';
import { tableStateProps } from '@/lib/tableStateProps';
import type { EventRule } from '@/services/event-rules-services';
import { fmtTime, fromNow } from '@/utils/format';

interface EventRulesTableProps {
  query: ReturnType<typeof useEventRules>;
  onEdit: (rule: EventRule) => void;
  onDelete: (rule: EventRule) => void;
}

const people = (n: number) => `Tells ${n} ${n === 1 ? 'person' : 'people'}`;

const does = (r: EventRule) =>
  [
    r.recipients.length ? people(r.recipients.length) : null,
    r.webhook_host ? `Calls ${r.webhook_host}` : null,
    r.change_password ? 'Changes the password' : null,
  ].filter((x): x is string => !!x);

export function EventRulesTable({ query, onEdit, onDelete }: EventRulesTableProps) {
  const { mutate: test, isPending, variables } = useTestWebhook();
  const columns: TableProps<EventRule>['columns'] = [
    {
      title: 'Rule',
      key: 'name',
      render: (_, r) => (
        <>
          <Space size={6}>
            {r.name}
            {!r.enabled && <StatusTag label="Off" />}
          </Space>
          <div className="text-xs opacity-65">Runs as {r.owner_name}</div>
        </>
      ),
    },
    {
      title: 'When',
      key: 'when',
      render: (_, r) => (
        <>
          <div className="flex max-w-md flex-wrap gap-1">
            {r.actions.map((a) => (
              <Tooltip key={a} title={a}>
                <Tag className="!m-0">{eventLabel(a)}</Tag>
              </Tooltip>
            ))}
          </div>
          <div className="text-xs opacity-65">
            {[
              r.outcome === 'failure' ? 'Only when it failed' : r.outcome === 'success' ? 'Only when it worked' : null,
              r.safe_name ? `In ${r.safe_name} and below` : null,
            ]
              .filter(Boolean)
              .join(' · ')}
          </div>
        </>
      ),
    },
    { title: 'Does', key: 'does', render: (_, r) => does(r).map((line) => <div key={line}>{line}</div>) },
    {
      title: 'Last time',
      key: 'last',
      render: (_, r) => (
        <>
          {r.last_matched_at ? (
            <Tooltip title={fmtTime(r.last_matched_at)}>
              {fromNow(r.last_matched_at)} ({r.match_count.toLocaleString()} in all)
            </Tooltip>
          ) : (
            'Not yet'
          )}
          {r.last_problem && (
            <Space size={6} align="start" className="max-w-md text-xs">
              <StatusTag label="Problem" variant={StatusVariant.DANGER} />
              <span>{r.last_problem}</span>
            </Space>
          )}
        </>
      ),
    },
    {
      title: '',
      key: 'actions',
      width: 230,
      render: (_, r) => (
        <Space size={4}>
          {r.webhook_host && (
            <Button
              variant="admin"
              size="small"
              loading={isPending && variables === r.id}
              onClick={() => test(r.id)}
            >
              Test call
            </Button>
          )}
          <Button variant="admin" size="small" onClick={() => onEdit(r)}>
            Edit
          </Button>
          <Button variant="admin" size="small" onClick={() => onDelete(r)}>
            Remove
          </Button>
        </Space>
      ),
    },
  ];
  return (
    <DataTable<EventRule>
      rowKey="id"
      {...tableStateProps(query, "Couldn't load the rules")}
      dataSource={query.data}
      pagination={false}
      columns={columns}
      locale={{ emptyText: 'No rules yet. Add one to hear about what matters.' }}
      scroll={{ x: 'max-content' }}
    />
  );
}

export default EventRulesTable;
