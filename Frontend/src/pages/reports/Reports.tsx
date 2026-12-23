import { PlusOutlined } from '@ant-design/icons';
import { Tabs } from 'antd';
import { useState } from 'react';
import { Button, ConfirmModal, PageShell } from '@/components';
import { FilesTable, ScheduleFormModal, SchedulesTable } from '@/features/reports/components';
import { useDeleteSchedule, useSchedules } from '@/features/reports/hooks';
import type { Schedule } from '@/services/reports-services';
import { notify } from '@/utils/notify';

/** Reports PAMX makes by itself, to download as CSV. */
export default function Reports() {
  const schedules = useSchedules();
  const [editing, setEditing] = useState<{ item: Schedule | null } | null>(null);
  const [removing, setRemoving] = useState<Schedule | null>(null);
  const { mutateAsync: remove } = useDeleteSchedule();

  return (
    <PageShell
      title="Reports"
      description="Reports that PAMX makes on a schedule. The newest 30 of each are kept."
      actions={
        <Button variant="primary" icon={<PlusOutlined />} onClick={() => setEditing({ item: null })}>
          New schedule
        </Button>
      }
    >
      <Tabs
        items={[
          { key: 'files', label: 'Finished', children: <FilesTable /> },
          {
            key: 'schedules',
            label: schedules.data?.length ? `Schedules (${schedules.data.length})` : 'Schedules',
            children: (
              <SchedulesTable query={schedules} onEdit={(item) => setEditing({ item })} onDelete={setRemoving} />
            ),
          },
        ]}
      />
      <ScheduleFormModal open={editing !== null} schedule={editing?.item ?? null} onClose={() => setEditing(null)} />
      <ConfirmModal
        open={removing !== null}
        danger
        title={`Remove the schedule ${removing?.name ?? ''}?`}
        description="The reports it already made are removed too. Download the ones you want to keep first."
        confirmLabel="Remove schedule"
        onCancel={() => setRemoving(null)}
        onConfirm={async () => {
          if (!removing) return;
          try {
            await remove(removing.id);
            notify.success('Schedule removed');
            setRemoving(null);
          } catch {
            // apiClient's interceptor already toasted the failure.
          }
        }}
      />
    </PageShell>
  );
}
