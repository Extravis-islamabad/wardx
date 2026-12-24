import { useMutation, useQueryClient } from '@tanstack/react-query';
import { safesKeys } from '@/features/safes/hooks/safesKeys';
import { personalService, type PersonalEntryInput } from '@/services/inventory-services';
import { inventoryKeys } from './inventoryKeys';

/** Finds the user's own folder, making it the first time. */
export function useOpenPersonalFolder() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => (await personalService.folder()).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: safesKeys.all }),
  });
}

export function useSavePersonalEntry() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, payload }: { id?: string; payload: PersonalEntryInput }) =>
      id ? personalService.update(id, payload) : personalService.create(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: inventoryKeys.accountsAll() });
      void qc.invalidateQueries({ queryKey: safesKeys.all });
    },
  });
}

export function useDeletePersonalEntry() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => personalService.remove(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: inventoryKeys.accountsAll() });
      void qc.invalidateQueries({ queryKey: safesKeys.all });
    },
  });
}
