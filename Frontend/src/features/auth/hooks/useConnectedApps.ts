import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { connectedAppsService } from '@/services/auth-services';
import { authKeys } from './authKeys';

export function useConnectedApps() {
  return useQuery({ queryKey: authKeys.apps(), queryFn: connectedAppsService.list });
}

export function useConnectApp() {
  return useMutation({ mutationFn: connectedAppsService.connect });
}

export function useDisconnectApp() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: connectedAppsService.disconnect,
    onSettled: () => qc.invalidateQueries({ queryKey: authKeys.apps() }),
  });
}
