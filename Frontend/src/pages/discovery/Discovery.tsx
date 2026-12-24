import { PlusOutlined } from '@ant-design/icons';
import { Tabs } from 'antd';
import { useState } from 'react';
import { Button, ConfirmModal, PageShell } from '@/components';
import {
  FindingsTable,
  RuleFormModal,
  RulesTable,
  SourceFormModal,
  SourcesTable,
} from '@/features/discovery/components';
import { useDeleteRule, useDeleteSource, useRules, useSources } from '@/features/discovery/hooks';
import type { Rule, Source } from '@/services/discovery-services';
import { notify } from '@/utils/notify';

type Tab = 'found' | 'sources' | 'rules';
type Removing = { kind: 'source'; item: Source } | { kind: 'rule'; item: Rule };

/** Find systems and accounts PAMX does not manage yet. */
export default function Discovery() {
  const sources = useSources();
  const rules = useRules();
  const [tab, setTab] = useState<Tab>('found');
  const [source, setSource] = useState<{ item: Source | null } | null>(null);
  const [rule, setRule] = useState<{ item: Rule | null } | null>(null);
  const [removing, setRemoving] = useState<Removing | null>(null);
  const { mutateAsync: removeSource } = useDeleteSource();
  const { mutateAsync: removeRule } = useDeleteRule();
  const waiting = sources.data?.reduce((n, s) => n + s.new_count, 0) ?? 0;

  return (
    <PageShell
      title="Find assets"
      description="Finds systems on your networks and logins on your systems, and brings them into PAMX."
      actions={
        tab === 'rules' ? (
          <Button variant="primary" icon={<PlusOutlined />} onClick={() => setRule({ item: null })}>
            New rule
          </Button>
        ) : (
          <Button variant="primary" icon={<PlusOutlined />} onClick={() => setSource({ item: null })}>
            New source
          </Button>
        )
      }
    >
      <Tabs
        activeKey={tab}
        onChange={(key) => setTab(key as Tab)}
        items={[
          {
            key: 'found',
            label: waiting ? `Found (${waiting} new)` : 'Found',
            children: <FindingsTable sources={sources.data} />,
          },
          {
            key: 'sources',
            label: 'Sources',
            children: (
              <SourcesTable
                query={sources}
                onEdit={(item) => setSource({ item })}
                onDelete={(item) => setRemoving({ kind: 'source', item })}
              />
            ),
          },
          {
            key: 'rules',
            label: 'Rules',
            children: (
              <RulesTable
                query={rules}
                onEdit={(item) => setRule({ item })}
                onDelete={(item) => setRemoving({ kind: 'rule', item })}
              />
            ),
          },
        ]}
      />
      <SourceFormModal open={source !== null} source={source?.item ?? null} onClose={() => setSource(null)} />
      <RuleFormModal
        open={rule !== null}
        rule={rule?.item ?? null}
        nextPosition={Math.max(0, ...(rules.data?.map((r) => r.position) ?? [])) + 1}
        onClose={() => setRule(null)}
      />
      <ConfirmModal
        open={removing !== null}
        danger
        title={`Remove the ${removing?.kind ?? ''} ${removing?.item.name ?? ''}?`}
        description={
          removing?.kind === 'source'
            ? 'Its list of findings goes too. Assets and credentials already imported stay.'
            : 'What it already imported or ignored stays as it is.'
        }
        confirmLabel={`Remove ${removing?.kind ?? ''}`}
        onCancel={() => setRemoving(null)}
        onConfirm={async () => {
          if (!removing) return;
          try {
            await (removing.kind === 'source' ? removeSource : removeRule)(removing.item.id);
            notify.success(removing.kind === 'source' ? 'Source removed' : 'Rule removed');
            setRemoving(null);
          } catch {
            // apiClient's interceptor already toasted the failure.
          }
        }}
      />
    </PageShell>
  );
}
