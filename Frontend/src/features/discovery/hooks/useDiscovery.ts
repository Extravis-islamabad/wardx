import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef } from 'react';
import { inventoryKeys } from '@/features/inventory/hooks/inventoryKeys';
import {
  discoveryService,
  type RulePayload,
  type Source,
  type SourcePayload,
} from '@/services/discovery-services';
import type { PageQuery } from '@/types/api';
import { discoveryKeys } from './discoveryKeys';

const WHILE_SCANNING_MS = 4000;

/** Running, or about to be started by the scheduler. */
export const isScanning = (s: Source) =>
  !!s.started_at || (!!s.due_at && new Date(s.due_at).getTime() <= Date.now());

/** Polls while a scan is under way, and refreshes the findings when one ends. */
export function useSources() {
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: discoveryKeys.sources(),
    queryFn: async () => (await discoveryService.sources()).data,
    refetchInterval: (q) => (q.state.data?.some(isScanning) ? WHILE_SCANNING_MS : false),
  });
  const scanning = !!query.data?.some(isScanning);
  const before = useRef(scanning);
  useEffect(() => {
    if (before.current && !scanning) void qc.invalidateQueries({ queryKey: ['discovery', 'findings'] });
    before.current = scanning;
  }, [scanning, qc]);
  return query;
}

export function useFindings(params: PageQuery) {
  return useQuery({
    queryKey: discoveryKeys.findings(params),
    queryFn: () => discoveryService.findings(params),
    placeholderData: keepPreviousData,
  });
}

export function useRules() {
  return useQuery({
    queryKey: discoveryKeys.rules(),
    queryFn: async () => (await discoveryService.rules()).data,
  });
}

function useDiscoveryChange<T, R>(mutationFn: (input: T) => Promise<R>, touchesInventory = false) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: discoveryKeys.all });
      if (touchesInventory) void qc.invalidateQueries({ queryKey: inventoryKeys.all });
    },
  });
}

export const useSaveSource = () =>
  useDiscoveryChange(({ id, payload }: { id: string | null; payload: SourcePayload }) =>
    discoveryService.saveSource(id, payload),
  );
export const useDeleteSource = () => useDiscoveryChange((id: string) => discoveryService.removeSource(id));
export const useScan = () => useDiscoveryChange((id: string) => discoveryService.scan(id));
export const useImportFindings = () =>
  useDiscoveryChange(
    ({ ids, safeId }: { ids: string[]; safeId: string | null }) => discoveryService.importFindings(ids, safeId),
    true,
  );
export const useSetFindingsStatus = () =>
  useDiscoveryChange(({ ids, status }: { ids: string[]; status: 'new' | 'ignored' }) =>
    discoveryService.setStatus(ids, status),
  );
export const useSaveRule = () =>
  useDiscoveryChange(({ id, payload }: { id: string | null; payload: RulePayload }) =>
    discoveryService.saveRule(id, payload),
  );
export const useDeleteRule = () => useDiscoveryChange((id: string) => discoveryService.removeRule(id));
