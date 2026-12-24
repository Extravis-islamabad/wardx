import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { mailService, type MailServerPayload, type MailWishes } from '@/services/mail-services';
import { mailKeys } from './mailKeys';

export function useMailServer() {
  return useQuery({
    queryKey: mailKeys.server(),
    queryFn: async () => (await mailService.server()).data ?? null,
  });
}

export function useMailPreferences() {
  return useQuery({
    queryKey: mailKeys.preferences(),
    queryFn: async () => (await mailService.preferences()).data,
  });
}

function useMailChange<T, R>(mutationFn: (input: T) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn, onSettled: () => qc.invalidateQueries({ queryKey: mailKeys.all }) });
}

export const useSaveMailServer = () => useMailChange((p: MailServerPayload) => mailService.save(p));
export const useRemoveMailServer = () => useMailChange((_: void) => mailService.remove());
export const useTestMailServer = () => useMailChange((_: void) => mailService.test());
export const useSetMailPreferences = () => useMailChange((w: MailWishes) => mailService.setPreferences(w));
