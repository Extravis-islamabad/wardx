import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { accountsService, type AccountInput, type SnmpSecret } from '@/services/inventory-services';
import type { PageQuery } from '@/types/api';
import { dashboardKeys } from '@/features/dashboard/hooks/dashboardKeys';
import { safesKeys } from '@/features/safes/hooks/safesKeys';
import { inventoryKeys } from './inventoryKeys';

export function useAccounts(params: PageQuery, options: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: inventoryKeys.accounts(params),
    queryFn: () => accountsService.list(params),
    enabled: options.enabled ?? true,
  });
}

export function useAccount(id: string) {
  return useQuery({
    queryKey: inventoryKeys.account(id),
    queryFn: async () => (await accountsService.get(id)).data,
    enabled: !!id,
  });
}

export function useStarAccount() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, starred }: { id: string; starred: boolean }) => accountsService.setStar(id, starred),
    onSuccess: () => qc.invalidateQueries({ queryKey: inventoryKeys.accountsAll() }),
  });
}

/** Marks the lists stale without refetching the page that is open. */
export function useNoteAccountOpened() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => accountsService.noteOpened(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: inventoryKeys.accountsAll(), refetchType: 'none' }),
  });
}

export function useCreateAccount() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: AccountInput) => accountsService.create(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: inventoryKeys.accountsAll() });
      void qc.invalidateQueries({ queryKey: dashboardKeys.all });
      void qc.invalidateQueries({ queryKey: safesKeys.all });
    },
  });
}

export function useUpdateAccount() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: Partial<AccountInput> }) =>
      accountsService.update(id, payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: inventoryKeys.accountsAll() });
      void qc.invalidateQueries({ queryKey: dashboardKeys.all });
      void qc.invalidateQueries({ queryKey: safesKeys.all });
    },
  });
}

export function useSetAccountSecret() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, value }: { id: string; value: string | SnmpSecret }) => accountsService.setSecret(id, value),
    onSuccess: () => qc.invalidateQueries({ queryKey: inventoryKeys.accountsAll() }),
  });
}

export function useSetAccountFields() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...payload }: { id: string; template_id: string | null; fields: Record<string, string> }) =>
      accountsService.setFields(id, payload),
    // Templates count their accounts.
    onSuccess: () => qc.invalidateQueries({ queryKey: inventoryKeys.all }),
  });
}

export function useDeleteAccount() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => accountsService.remove(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: inventoryKeys.accountsAll() });
      void qc.invalidateQueries({ queryKey: safesKeys.all });
    },
  });
}
