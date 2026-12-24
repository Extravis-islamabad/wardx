import type { PageQuery } from '@/types/api';

/** Identity (users + directory) query-key factory. Re-exported via src/lib/queryKeys.ts. */
export const identityKeys = {
  all: ['identity'] as const,
  usersAll: () => ['identity', 'users'] as const,
  users: (params: PageQuery) => ['identity', 'users', params] as const,
  roles: () => ['identity', 'roles'] as const,
  permissionCatalog: () => ['identity', 'permission-catalog'] as const,
  networks: () => ['identity', 'networks'] as const,
  encryptionKeys: () => ['identity', 'encryption-keys'] as const,
  masterKey: () => ['identity', 'master-key'] as const,
  sso: () => ['identity', 'sso'] as const,
  secondStep: () => ['identity', 'second-step'] as const,
  directory: () => ['identity', 'directory'] as const,
};
