import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ssoService, type SsoProviderPayload } from '@/services/identity-services';
import { identityKeys } from './identityKeys';

export function useSsoProviders() {
  return useQuery({
    queryKey: identityKeys.sso(),
    queryFn: async () => (await ssoService.list()).data,
  });
}

function useSsoChange<T, R>(mutationFn: (input: T) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn, onSuccess: () => qc.invalidateQueries({ queryKey: identityKeys.sso() }) });
}

export const useSaveSsoProvider = () =>
  useSsoChange(({ id, payload }: { id: string | null; payload: SsoProviderPayload }) => ssoService.save(id, payload));
export const useDeleteSsoProvider = () => useSsoChange((id: string) => ssoService.remove(id));

export const useTestSsoProvider = () =>
  useMutation({ mutationFn: async (id: string) => (await ssoService.test(id)).data.message });
export const useReadSsoMetadata = () =>
  useMutation({ mutationFn: async (xml: string) => (await ssoService.readMetadata(xml)).data });
