import { PlusOutlined } from '@ant-design/icons';
import { Tabs } from 'antd';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Button, ConfirmModal, PageShell } from '@/components';
import { CustomReportsTable, FilesTable, ScheduleFormModal, SchedulesTable } from '@/features/reports/components';
import { useCustomReports, useDeleteCustomReport, useDeleteSchedule, useSchedules } from '@/features/reports/hooks';
import { NEW_REPORT } from '@/features/reports/schemas/customReports';
import { buildPath } from '@/features/reports/schemas/reportPaths';
import type { CustomReport, Schedule } from '@/services/reports-services';
import { notify } from '@/utils/notify';

/** Reports PAMX makes by itself, to download as CSV. */
export default function Reports() {
  const schedules = useSchedules();
  const [editing, setEditing] = useState<{ item: Schedule | null; report?: CustomReport } | null>(null);
  const [removing, setRemoving] = useState<Schedule | null>(null);
  const navigate = useNavigate();
  const custom = useCustomReports();
  const [removingReport, setRemovingReport] = useState<CustomReport | null>(null);
  const { mutateAsync: removeReport } = useDeleteCustomReport();
  const { mutateAsync: remove } = useDeleteSchedule();

  return (
    <PageShell
      title="Reports"
      description="Reports made on a schedule, and reports you put together yourself."
      actions={
        <>
          <Button variant="admin" icon={<PlusOutlined />} onClick={() => setEditing({ item: null })}>
            New schedule
          </Button>
          <Button variant="primary" icon={<PlusOutlined />} onClick={() => navigate(buildPath(NEW_REPORT))}>
            Build a report
          </Button>
        </>
      }
    >
      <Tabs
        items={[
          { key: 'files', label: 'Finished', children: <FilesTable /> },
          {
            key: 'custom',
            label: custom.data?.length ? `Custom reports (${custom.data.length})` : 'Custom reports',
            children: (
              <CustomReportsTable
                query={custom}
                onSchedule={(report) => setEditing({ item: null, report })}
                onDelete={setRemovingReport}
              />
            ),
          },
          {
            key: 'schedules',
            label: schedules.data?.length ? `Schedules (${schedules.data.length})` : 'Schedules',
            children: (
              <SchedulesTable query={schedules} onEdit={(item) => setEditing({ item })} onDelete={setRemoving} />
            ),
          },
        ]}
      />
      <ScheduleFormModal
        open={editing !== null}
        schedule={editing?.item ?? null}
        report={editing?.report}
        onClose={() => setEditing(null)}
      />
      <ConfirmModal
        open={removingReport !== null}
        danger
        title={`Remove the report ${removingReport?.name ?? ''}?`}
        description="Its columns and conditions are lost. A report that a schedule makes cannot be removed."
        confirmLabel="Remove report"
        onCancel={() => setRemovingReport(null)}
        onConfirm={async () => {
          if (!removingReport) return;
          try {
            await removeReport(removingReport.id);
            notify.success('Report removed');
            setRemovingReport(null);
          } catch {
            // apiClient's interceptor already toasted the failure.
          }
        }}
      />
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
