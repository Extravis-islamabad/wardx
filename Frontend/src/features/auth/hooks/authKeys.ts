/** Auth query-key factory. Re-exported via src/lib/queryKeys.ts. */
export const authKeys = {
  all: ['auth'] as const,
  me: () => ['auth', 'me'] as const,
  mfa: () => ['auth', 'mfa'] as const,
  securityKeys: () => ['auth', 'mfa', 'keys'] as const,
  options: () => ['auth', 'options'] as const,
  apps: () => ['auth', 'apps'] as const,
  sso: (company: string) => ['auth', 'sso', company] as const,
};
