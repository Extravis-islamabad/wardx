import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { networksService, type NetworkPayload } from '@/services/identity-services';
import { identityKeys } from './identityKeys';

export function useNetworks() {
  return useQuery({
    queryKey: identityKeys.networks(),
    queryFn: async () => (await networksService.list()).data,
  });
}

function useNetworkChange<T>(mutationFn: (input: T) => Promise<unknown>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn, onSuccess: () => qc.invalidateQueries({ queryKey: identityKeys.networks() }) });
}

export const useSaveNetwork = () =>
  useNetworkChange(({ id, payload }: { id: string | null; payload: NetworkPayload }) =>
    id ? networksService.update(id, payload) : networksService.create(payload),
  );

export const useDeleteNetwork = () => useNetworkChange((id: string) => networksService.remove(id));
