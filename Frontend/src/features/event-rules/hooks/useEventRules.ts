import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { eventRulesService, type EventRulePayload } from '@/services/event-rules-services';
import { notify } from '@/utils/notify';
import { eventRulesKeys } from './eventRulesKeys';

export function useEventRules() {
  return useQuery({
    queryKey: eventRulesKeys.all,
    queryFn: async () => (await eventRulesService.list()).data,
  });
}

function useEventRulesChange<T, R>(mutationFn: (input: T) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: () => qc.invalidateQueries({ queryKey: eventRulesKeys.all }),
  });
}

export const useSaveEventRule = () =>
  useEventRulesChange(({ id, payload }: { id: string | null; payload: EventRulePayload }) =>
    eventRulesService.save(id, payload),
  );
export const useDeleteEventRule = () => useEventRulesChange((id: string) => eventRulesService.remove(id));

/** Calls the rule's web address now and says how that went. */
export function useTestWebhook() {
  return useMutation({
    mutationFn: async (id: string) => (await eventRulesService.test(id)).data,
    onSuccess: ({ ok, problem }) =>
      ok ? notify.success('The web address answered') : notify.error(problem ?? 'The call failed'),
  });
}
