import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { thisDeviceId, turnOffPush, turnOnPush } from '@/lib/thisDevice';
import { pushService } from '@/services/push-services';
import { notifyKeys } from './notifyKeys';

export function useDevices() {
  return useQuery({ queryKey: notifyKeys.devices(), queryFn: () => pushService.devices() });
}

function useDeviceChange<T>(mutationFn: (input: T) => Promise<void>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn, onSettled: () => qc.invalidateQueries({ queryKey: notifyKeys.devices() }) });
}

export const useTurnOnPush = () => useDeviceChange((user: string) => turnOnPush(user));
export const useRemoveDevice = () =>
  useDeviceChange((id: string) => (id === thisDeviceId() ? turnOffPush() : pushService.remove(id)));
export const useTestDevice = () => useDeviceChange((id: string) => pushService.test(id));
