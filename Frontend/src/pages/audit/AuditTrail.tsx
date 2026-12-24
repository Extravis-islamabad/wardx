import { DownloadOutlined, SafetyOutlined } from '@ant-design/icons';
import { useState } from 'react';
import { Button, PageShell } from '@/components';
import { usePagination } from '@/hooks';
import { AuditFilterBar, AuditTable, ChainVerificationResult } from '@/features/audit/components';
import { useAuditEvents, useExportAudit, useVerifyAuditChain } from '@/features/audit/hooks';
import AuditKpis from '@/features/audit/components/AuditKpis';
import type { AuditFilters } from '@/services/audit-services';

const AUDIT_PAGE_SIZE = 50;

/** Every action by every person: changes, views, refusals and failures. */
export default function AuditTrail() {
  const [filters, setFilters] = useState<AuditFilters>({});
  const { page, page_size, setPage, paginationFor } = usePagination({ defaultPageSize: AUDIT_PAGE_SIZE });
  const events = useAuditEvents({ page, page_size, ...filters });
  const verify = useVerifyAuditChain();
  const exportCsv = useExportAudit();

  return (
    <PageShell
      kpis={<AuditKpis />}
      title="Activity log"
      description="Every action in PAMX, who did it and from where. Events cannot be edited or deleted."
      actions={
        <>
          <Button icon={<DownloadOutlined />} loading={exportCsv.isPending} onClick={() => exportCsv.mutate(filters)}>
            Export CSV
          </Button>
          <Button icon={<SafetyOutlined />} loading={verify.isPending} onClick={() => verify.mutate()}>
            Verify integrity
          </Button>
        </>
      }
    >
      <AuditFilterBar
        value={filters}
        onChange={(next) => {
          setFilters(next);
          setPage(1);
        }}
      />
      <ChainVerificationResult result={verify.data} error={verify.error} />
      <AuditTable query={events} pagination={paginationFor(events.data?.total)} />
    </PageShell>
  );
}
