import { useMutation, useQuery } from '@tanstack/react-query';
import dayjs from 'dayjs';
import { auditService, type AuditFilters } from '@/services/audit-services';
import type { PageQuery } from '@/types/api';
import { saveBlob } from '@/utils/saveBlob';
import { auditKeys } from './auditKeys';

export function useAuditEvents(params: PageQuery) {
  return useQuery({
    queryKey: auditKeys.events(params),
    queryFn: () => auditService.list(params),
  });
}

/** Downloads the matching events as a CSV file. */
export function useExportAudit() {
  return useMutation({
    mutationFn: async (filters: AuditFilters) => {
      saveBlob(await auditService.export(filters), `pamx-audit-trail-${dayjs().format('YYYY-MM-DD-HHmm')}.csv`);
    },
  });
}

/** Re-walks the hash chain server-side. */
export function useVerifyAuditChain() {
  return useMutation({
    mutationFn: async () => (await auditService.verify()).data,
  });
}
