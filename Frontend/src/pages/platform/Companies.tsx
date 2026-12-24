import { PlusOutlined } from '@ant-design/icons';
import { useState } from 'react';
import { Button, ConfirmModal, PageShell } from '@/components';
import { AddCompanyModal, CompaniesTable, RenameCompanyModal } from '@/features/companies/components';
import { useCompanies, useUpdateCompany } from '@/features/companies/hooks';
import type { Company } from '@/services/identity-services';
import { notify } from '@/utils/notify';

/** The companies that share this PAMX installation. */
export default function Companies() {
  const companies = useCompanies();
  const { mutateAsync: update } = useUpdateCompany();
  const [adding, setAdding] = useState(false);
  const [renaming, setRenaming] = useState<Company | null>(null);
  const [suspending, setSuspending] = useState<Company | null>(null);

  const setSuspended = async (company: Company, suspended: boolean) => {
    try {
      await update({ id: company.id, suspended });
      notify.success(suspended ? `${company.name} is suspended` : `${company.name} is active again`);
      setSuspending(null);
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <PageShell
      title="Companies"
      description="Each company has its own database, users, vault and activity log. You manage the list, not what is inside."
      actions={
        <Button variant="primary" icon={<PlusOutlined />} onClick={() => setAdding(true)}>
          Add company
        </Button>
      }
    >
      <CompaniesTable
        query={companies}
        onRename={setRenaming}
        onSuspend={setSuspending}
        onResume={(c) => void setSuspended(c, false)}
      />
      <AddCompanyModal open={adding} onClose={() => setAdding(false)} />
      <RenameCompanyModal company={renaming} onClose={() => setRenaming(null)} />
      <ConfirmModal
        open={suspending !== null}
        danger
        title={`Suspend ${suspending?.name ?? ''}?`}
        description="Its people are signed out, its live sessions end and its applications stop getting passwords. Nothing is deleted, and you can resume it."
        confirmLabel="Suspend"
        onCancel={() => setSuspending(null)}
        onConfirm={async () => {
          if (suspending) await setSuspended(suspending, true);
        }}
      />
    </PageShell>
  );
}
