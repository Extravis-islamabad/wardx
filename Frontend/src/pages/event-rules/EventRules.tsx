import { PlusOutlined } from '@ant-design/icons';
import { useState } from 'react';
import { Button, ConfirmModal, PageShell } from '@/components';
import { EventRuleFormModal, EventRulesTable } from '@/features/event-rules/components';
import { useDeleteEventRule, useEventRules } from '@/features/event-rules/hooks';
import type { EventRule } from '@/services/event-rules-services';
import { notify } from '@/utils/notify';

/** What PAMX does by itself when something happens. */
export default function EventRules() {
  const rules = useEventRules();
  const [editing, setEditing] = useState<{ item: EventRule | null } | null>(null);
  const [removing, setRemoving] = useState<EventRule | null>(null);
  const { mutateAsync: remove } = useDeleteEventRule();

  return (
    <PageShell
      title="Alerts and automation"
      description="When something happens in PAMX, tell people, call a web address or change the password."
      actions={
        <Button variant="primary" icon={<PlusOutlined />} onClick={() => setEditing({ item: null })}>
          New rule
        </Button>
      }
    >
      <EventRulesTable query={rules} onEdit={(item) => setEditing({ item })} onDelete={setRemoving} />
      <EventRuleFormModal open={editing !== null} rule={editing?.item ?? null} onClose={() => setEditing(null)} />
      <ConfirmModal
        open={removing !== null}
        danger
        title={`Remove the rule ${removing?.name ?? ''}?`}
        description="Web calls it was still trying to make are dropped."
        confirmLabel="Remove rule"
        onCancel={() => setRemoving(null)}
        onConfirm={async () => {
          if (!removing) return;
          try {
            await remove(removing.id);
            notify.success('Rule removed');
            setRemoving(null);
          } catch {
            // apiClient's interceptor already toasted the failure.
          }
        }}
      />
    </PageShell>
  );
}
