import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { accountFilesService } from '@/services/inventory-services';
import { inventoryKeys } from './inventoryKeys';

export function useAccountFiles(accountId: string | undefined) {
  return useQuery({
    queryKey: inventoryKeys.accountFiles(accountId ?? ''),
    queryFn: () => accountFilesService.list(accountId!),
    enabled: !!accountId,
  });
}

/** Adds and deletes; the list is read again after each. */
export function useChangeAccountFiles(accountId: string) {
  const qc = useQueryClient();
  const onSettled = () => qc.invalidateQueries({ queryKey: inventoryKeys.accountFiles(accountId) });
  return {
    add: useMutation({ mutationFn: (file: File) => accountFilesService.add(accountId, file), onSettled }),
    remove: useMutation({ mutationFn: (fileId: string) => accountFilesService.remove(accountId, fileId), onSettled }),
  };
}
