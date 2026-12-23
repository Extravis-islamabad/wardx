import { useMutation, useQuery } from '@tanstack/react-query';
import dayjs from 'dayjs';
import { auditService, type AuditFilters } from '@/services/audit-services';
import type { PageQuery } from '@/types/api';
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
      const url = URL.createObjectURL(await auditService.export(filters));
      const link = document.createElement('a');
      link.href = url;
      link.download = `pamx-audit-trail-${dayjs().format('YYYY-MM-DD-HHmm')}.csv`;
      link.click();
      URL.revokeObjectURL(url);
    },
  });
}

/** Re-walks the hash chain server-side. */
export function useVerifyAuditChain() {
  return useMutation({
    mutationFn: async () => (await auditService.verify()).data,
  });
}
