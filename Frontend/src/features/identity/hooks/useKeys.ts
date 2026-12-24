import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { keysService, type KeyPurpose } from '@/services/identity-services';
import { identityKeys } from './identityKeys';

const WHILE_MOVING_MS = 10_000;

export function useEncryptionKeys() {
  return useQuery({
    queryKey: identityKeys.encryptionKeys(),
    queryFn: async () => (await keysService.list()).data,
    refetchInterval: (q) => (q.state.data?.some((k) => k.waiting || k.master_waiting) ? WHILE_MOVING_MS : false),
  });
}

export function useMasterKey() {
  return useQuery({
    queryKey: identityKeys.masterKey(),
    queryFn: async () => (await keysService.master()).data,
  });
}

export function useRotateKey() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (purpose: KeyPurpose) => keysService.rotate(purpose),
    onSuccess: ({ data }) => qc.setQueryData(identityKeys.encryptionKeys(), data),
  });
}
