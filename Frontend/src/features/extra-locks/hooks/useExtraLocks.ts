import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { inventoryKeys } from '@/features/inventory/hooks/inventoryKeys';
import { extraLocksService } from '@/services/extra-locks-services';
import { extraLocksKeys } from './extraLocksKeys';

export const useHasLockPassword = () =>
  useQuery({ queryKey: extraLocksKeys.password(), queryFn: extraLocksService.hasPassword });

export const useExtraLocks = (enabled = true) =>
  useQuery({ queryKey: extraLocksKeys.list(), queryFn: extraLocksService.list, enabled });

export const useLockPeople = (enabled: boolean) =>
  useQuery({ queryKey: extraLocksKeys.people(), queryFn: extraLocksService.people, enabled });

function useLockChange<T>(mutationFn: (input: T) => Promise<void>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: extraLocksKeys.all });
      void qc.invalidateQueries({ queryKey: inventoryKeys.accountsAll() });
    },
  });
}

export const useSetLockPassword = () => useLockChange(extraLocksService.setPassword);
export const useForgetLockPassword = () => useLockChange<void>(() => extraLocksService.forgetPassword());
export const useCreateLock = () => useLockChange(extraLocksService.create);
export const useDeleteLock = () => useLockChange((id: string) => extraLocksService.remove(id));
export const useAddLockMember = () =>
  useLockChange((m: { id: string; userId: string; password: string }) =>
    extraLocksService.addMember(m.id, m.userId, m.password),
  );
export const useRemoveLockMember = () =>
  useLockChange((m: { id: string; userId: string }) => extraLocksService.removeMember(m.id, m.userId));
export const useLockAccount = () =>
  useLockChange((a: { accountId: string; lockId: string; password: string }) =>
    extraLocksService.lockAccount(a.accountId, a.lockId, a.password),
  );
export const useUnlockAccount = () =>
  useLockChange((a: { accountId: string; how: { password: string } | { discard: true } }) =>
    extraLocksService.unlockAccount(a.accountId, a.how),
  );
