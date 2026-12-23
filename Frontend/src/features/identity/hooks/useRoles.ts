import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { rolesService, type RolePayload } from '@/services/identity-services';
import { authKeys } from '@/features/auth/hooks/authKeys';
import { identityKeys } from './identityKeys';

export function useRoles() {
  return useQuery({
    queryKey: identityKeys.roles(),
    queryFn: async () => (await rolesService.list()).data,
  });
}

/** The permissions a custom role can hold. Fixed per release. */
export function usePermissionCatalog() {
  return useQuery({
    queryKey: identityKeys.permissionCatalog(),
    queryFn: async () => (await rolesService.catalog()).data,
    staleTime: Infinity,
  });
}

function useRoleChange<T>(mutationFn: (input: T) => Promise<unknown>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: () =>
      Promise.all([
        qc.invalidateQueries({ queryKey: identityKeys.roles() }),
        qc.invalidateQueries({ queryKey: identityKeys.usersAll() }),
        // It may be the signed-in person's own role.
        qc.invalidateQueries({ queryKey: authKeys.me() }),
      ]),
  });
}

export const useSaveRole = () =>
  useRoleChange(({ id, payload }: { id: string | null; payload: RolePayload }) =>
    id ? rolesService.update(id, payload) : rolesService.create(payload),
  );

export const useDeleteRole = () => useRoleChange((id: string) => rolesService.remove(id));
