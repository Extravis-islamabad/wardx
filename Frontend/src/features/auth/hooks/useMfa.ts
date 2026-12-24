import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { tokens } from '@/lib/authStorage';
import { makeKey } from '@/features/auth/securityKeys';
import { mfaService, type MfaEnableResult, type MfaProof } from '@/services/auth-services';
import { authKeys } from './authKeys';

/** Turning it on ends the old tokens, so the new ones have to be there before anything is asked again. */
const withNewTokens = (result: MfaEnableResult): MfaEnableResult => {
  if (result.tokens) tokens.set(result.tokens);
  return result;
};

export function useMfaStatus() {
  return useQuery({
    queryKey: authKeys.mfa(),
    queryFn: async () => (await mfaService.status()).data,
  });
}

export function useStartMfaSetup() {
  return useMutation({
    mutationFn: async (proof?: MfaProof) => (await mfaService.setup(proof)).data,
  });
}

export function useEnableMfa() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (code: string) => withNewTokens((await mfaService.enable(code)).data),
    onSuccess: () => qc.invalidateQueries({ queryKey: authKeys.mfa() }),
  });
}

export function useDisableMfa() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (proof: MfaProof) => mfaService.disable(proof),
    onSuccess: () => qc.invalidateQueries({ queryKey: authKeys.mfa() }),
  });
}

export function useRegenerateRecoveryCodes() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (proof: MfaProof) => (await mfaService.regenerateRecoveryCodes(proof)).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: authKeys.mfa() }),
  });
}

export function useSecurityKeys() {
  return useQuery({
    queryKey: authKeys.securityKeys(),
    queryFn: async () => (await mfaService.keys()).data,
  });
}

/** Has the browser make a credential on a key, and stores its public half. */
export function useAddSecurityKey() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ name, proof }: { name: string; proof?: MfaProof }) =>
      withNewTokens((await mfaService.addKey(name, await makeKey((await mfaService.beginKey(proof)).data))).data),
    onSuccess: () => qc.invalidateQueries({ queryKey: authKeys.mfa() }),
  });
}

export function useRemoveSecurityKey() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, proof }: { id: string; proof: MfaProof }) => mfaService.removeKey(id, proof),
    onSuccess: () => qc.invalidateQueries({ queryKey: authKeys.mfa() }),
  });
}
