import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import dayjs from 'dayjs';
import { useEffect, useRef } from 'react';
import {
  reportsService,
  type ReportFile,
  type Schedule,
  type SchedulePayload,
} from '@/services/reports-services';
import type { PageQuery } from '@/types/api';
import { saveBlob } from '@/utils/saveBlob';
import { reportsKeys } from './reportsKeys';

const WHILE_MAKING_MS = 4000;

/** Being made, or about to be started by the scheduler. */
export const isMaking = (s: Schedule) =>
  !!s.started_at || (!!s.due_at && new Date(s.due_at).getTime() <= Date.now());

/** Polls while a report is being made, and refreshes the files when it is done. */
export function useSchedules() {
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: reportsKeys.schedules(),
    queryFn: async () => (await reportsService.schedules()).data,
    refetchInterval: (q) => (q.state.data?.some(isMaking) ? WHILE_MAKING_MS : false),
  });
  const making = !!query.data?.some(isMaking);
  const before = useRef(making);
  useEffect(() => {
    if (before.current && !making) void qc.invalidateQueries({ queryKey: ['reports', 'files'] });
    before.current = making;
  }, [making, qc]);
  return query;
}

export function useReportFiles(params: PageQuery) {
  return useQuery({
    queryKey: reportsKeys.files(params),
    queryFn: () => reportsService.files(params),
    placeholderData: keepPreviousData,
  });
}

export function useReaders(enabled: boolean) {
  return useQuery({
    queryKey: reportsKeys.readers(),
    queryFn: async () => (await reportsService.readers()).data,
    enabled,
  });
}

function useReportsChange<T, R>(mutationFn: (input: T) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: () => qc.invalidateQueries({ queryKey: reportsKeys.all }),
  });
}

export const useSaveSchedule = () =>
  useReportsChange(({ id, payload }: { id: string | null; payload: SchedulePayload }) =>
    reportsService.save(id, payload),
  );
export const useDeleteSchedule = () => useReportsChange((id: string) => reportsService.remove(id));
export const useRunSchedule = () => useReportsChange((id: string) => reportsService.run(id));

export function useDownloadReport() {
  return useMutation({
    mutationFn: async (file: ReportFile) => {
      const slug = file.name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'report';
      saveBlob(await reportsService.download(file.id), `pamx-${slug}-${dayjs(file.created_at).format('YYYY-MM-DD')}.csv`);
    },
  });
}
