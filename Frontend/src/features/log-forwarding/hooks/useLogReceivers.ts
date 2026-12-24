import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { logReceiversService, type LogReceiverPayload } from '@/services/log-receivers-services';
import { notify } from '@/utils/notify';
import { logReceiversKeys } from './logReceiversKeys';

export function useLogReceivers() {
  return useQuery({
    queryKey: logReceiversKeys.all,
    queryFn: async () => (await logReceiversService.list()).data,
    // Whether events arrive is what people come here to see.
    refetchInterval: 15_000,
  });
}

function useLogReceiversChange<T, R>(mutationFn: (input: T) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn, onSuccess: () => qc.invalidateQueries({ queryKey: logReceiversKeys.all }) });
}

export const useSaveLogReceiver = () =>
  useLogReceiversChange(({ id, payload }: { id: string | null; payload: LogReceiverPayload }) =>
    logReceiversService.save(id, payload),
  );
export const useDeleteLogReceiver = () => useLogReceiversChange((id: string) => logReceiversService.remove(id));

export function useTestLogReceiver() {
  return useMutation({
    mutationFn: async (id: string) => (await logReceiversService.test(id)).data,
    onSuccess: ({ ok, problem }) =>
      ok ? notify.success('Sent. Look for log_receiver.test there') : notify.error(problem ?? 'Sending failed'),
  });
}
