import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { secondStepService, type SecondStepPayload } from '@/services/identity-services';
import { identityKeys } from './identityKeys';

export function useSecondStep() {
  return useQuery({
    queryKey: identityKeys.secondStep(),
    queryFn: async () => (await secondStepService.get()).data ?? null,
  });
}

function useSecondStepChange<T, R>(mutationFn: (input: T) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn, onSettled: () => qc.invalidateQueries({ queryKey: identityKeys.secondStep() }) });
}

export const useSaveSecondStep = () => useSecondStepChange((p: SecondStepPayload) => secondStepService.save(p));
export const useRemoveSecondStep = () => useSecondStepChange((_: void) => secondStepService.remove());
export const useTestSecondStep = () =>
  useSecondStepChange(async (code: string) => (await secondStepService.test(code)).data.message);
