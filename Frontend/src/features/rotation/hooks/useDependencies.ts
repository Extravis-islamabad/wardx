import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { dependenciesService, type DependencyHost, type Use } from '@/services/rotation-services';
import { rotationKeys } from './rotationKeys';

const LIVE_MS = 5000;

export function useDependencies(accountId: string) {
  return useQuery({
    queryKey: rotationKeys.dependencies(accountId),
    queryFn: async () => (await dependenciesService.list(accountId)).data,
    refetchInterval: (q) => (q.state.data?.some((d) => d.status === 'waiting') ? LIVE_MS : false),
  });
}

export function useFindUses(accountId: string) {
  return useMutation({ mutationFn: async (host: DependencyHost) => (await dependenciesService.find(accountId, host)).data });
}

export function useChangeDependencies(accountId: string) {
  const qc = useQueryClient();
  const onSuccess = () => qc.invalidateQueries({ queryKey: rotationKeys.dependencies(accountId) });
  return {
    add: useMutation({
      mutationFn: (payload: DependencyHost & { uses: Use[]; restart: boolean }) =>
        dependenciesService.add(accountId, payload),
      onSuccess,
    }),
    setRestart: useMutation({
      mutationFn: ({ id, restart }: { id: string; restart: boolean }) =>
        dependenciesService.setRestart(accountId, id, restart),
      onSuccess,
    }),
    updateNow: useMutation({ mutationFn: (id: string) => dependenciesService.updateNow(accountId, id), onSuccess }),
    remove: useMutation({ mutationFn: (id: string) => dependenciesService.remove(accountId, id), onSuccess }),
  };
}
