import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import dayjs from 'dayjs';
import {
  customReportsService,
  type CustomReportPayload,
  type ReportDefinition,
} from '@/services/reports-services';
import { saveBlob } from '@/utils/saveBlob';
import { reportsKeys } from './reportsKeys';

/** What reports can be about, as far as this person may see it. */
export function useDatasets() {
  return useQuery({
    queryKey: reportsKeys.datasets(),
    queryFn: async () => (await customReportsService.datasets()).data,
    staleTime: Infinity,
  });
}

export function useCustomReports() {
  return useQuery({
    queryKey: reportsKeys.custom(),
    queryFn: async () => (await customReportsService.list()).data,
  });
}

export function useSaveCustomReport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, payload }: { id: string | null; payload: CustomReportPayload }) =>
      (await customReportsService.save(id, payload)).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: reportsKeys.custom() }),
  });
}

export function useDeleteCustomReport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => customReportsService.remove(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: reportsKeys.custom() }),
  });
}

export function usePreviewReport() {
  return useMutation({
    mutationFn: async (definition: ReportDefinition) => (await customReportsService.preview(definition)).data,
  });
}

export function useExportReport() {
  return useMutation({
    mutationFn: async ({ name, definition }: { name: string; definition: ReportDefinition }) => {
      const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'report';
      saveBlob(await customReportsService.export(name, definition), `pamx-${slug}-${dayjs().format('YYYY-MM-DD')}.csv`);
    },
  });
}
