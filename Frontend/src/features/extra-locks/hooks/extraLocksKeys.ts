/** Extra-lock query-key factory. Re-exported via src/lib/queryKeys.ts. */
export const extraLocksKeys = {
  all: ['extra-locks'] as const,
  password: () => ['extra-locks', 'password'] as const,
  list: () => ['extra-locks', 'list'] as const,
  people: () => ['extra-locks', 'people'] as const,
};
