import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { inventoryKeys } from '@/features/inventory/hooks/inventoryKeys';
import { changersService, type ChangerPayload } from '@/services/inventory-services';

export function useChangers(options: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: inventoryKeys.changers(),
    queryFn: async () => (await changersService.list()).data,
    enabled: options.enabled ?? true,
  });
}

function useChange<T>(mutationFn: (input: T) => Promise<unknown>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn, onSuccess: () => qc.invalidateQueries({ queryKey: inventoryKeys.changers() }) });
}

export const useSaveChanger = () =>
  useChange(({ id, payload }: { id: string | null; payload: ChangerPayload }) =>
    id ? changersService.update(id, payload) : changersService.create(payload),
  );

export const useDeleteChanger = () => useChange((id: string) => changersService.remove(id));
