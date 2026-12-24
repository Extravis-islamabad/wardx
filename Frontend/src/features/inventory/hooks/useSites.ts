import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { sitesService, type SitePayload } from '@/services/inventory-services';
import { inventoryKeys } from './inventoryKeys';

const LIVE_MS = 5000;

export function useSites(options: { live?: boolean } = {}) {
  return useQuery({
    queryKey: inventoryKeys.sites(),
    queryFn: async () => (await sitesService.list()).data,
    refetchInterval: options.live ? LIVE_MS : false,
  });
}

export function useEngineSetup(siteId: string, engineId: string) {
  return useQuery({
    queryKey: [...inventoryKeys.sites(), siteId, engineId],
    queryFn: async () => (await sitesService.setup(siteId, engineId)).data,
  });
}

export function useChangeSites() {
  const qc = useQueryClient();
  const onSuccess = () => qc.invalidateQueries({ queryKey: inventoryKeys.sites() });
  return {
    save: useMutation({
      mutationFn: ({ id, payload }: { id: string | null; payload: SitePayload }) => sitesService.save(id, payload),
      onSuccess,
    }),
    remove: useMutation({ mutationFn: (id: string) => sitesService.remove(id), onSuccess }),
    addEngine: useMutation({
      mutationFn: ({ id, ...payload }: { id: string; name: string; public_key: string }) =>
        sitesService.addEngine(id, payload),
      onSuccess,
    }),
    removeEngine: useMutation({
      mutationFn: ({ id, engineId }: { id: string; engineId: string }) => sitesService.removeEngine(id, engineId),
      onSuccess,
    }),
  };
}
