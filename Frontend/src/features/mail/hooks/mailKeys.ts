/** Mail query-key factory. Re-exported via src/lib/queryKeys.ts. */
export const mailKeys = {
  all: ['mail'] as const,
  server: () => ['mail', 'server'] as const,
  preferences: () => ['mail', 'preferences'] as const,
};
