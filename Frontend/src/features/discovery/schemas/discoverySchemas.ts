import { z } from 'zod';
import type { Rule, RulePayload, Source, SourcePayload } from '@/services/discovery-services';

/** The ports PAMX knows a system by. */
export const SCAN_PORTS = [
  { value: 22, label: '22 · SSH' },
  { value: 23, label: '23 · Telnet' },
  { value: 636, label: '636 · Active Directory' },
  { value: 1433, label: '1433 · SQL Server' },
  { value: 2484, label: '2484 · Oracle over TLS' },
  { value: 3306, label: '3306 · MySQL' },
  { value: 3389, label: '3389 · Remote Desktop' },
  { value: 5432, label: '5432 · PostgreSQL' },
  { value: 5900, label: '5900 · VNC' },
];
export const NEVER = 0;
export const SCHEDULES = [
  { value: NEVER, label: 'Only when I start it' },
  { value: 1, label: 'Every hour' },
  { value: 6, label: 'Every 6 hours' },
  { value: 24, label: 'Every day' },
  { value: 168, label: 'Every week' },
];

export const sourceFormSchema = z
  .object({
    name: z.string().trim().min(2, 'At least 2 characters').max(120),
    kind: z.enum(['network', 'accounts']),
    cidrs: z.array(z.string()),
    ports: z.array(z.number()),
    account_id: z.string().nullable(),
    site_id: z.string().nullable(),
    interval_hours: z.number(),
  })
  .superRefine((v, ctx) => {
    const need = (path: string, message: string) => ctx.addIssue({ code: 'custom', path: [path], message });
    if (v.kind === 'accounts' && !v.account_id) need('account_id', 'Choose the credential PAMX logs in with');
    if (v.kind === 'network' && !v.cidrs.length) need('cidrs', 'Add an address or a range');
    if (v.kind === 'network' && !v.ports.length) need('ports', 'Choose at least one port');
  });
export type SourceFormValues = z.infer<typeof sourceFormSchema>;

export const sourceFormValues = (s: Source | null): SourceFormValues => ({
  name: s?.name ?? '',
  kind: s?.kind ?? 'network',
  cidrs: s?.cidrs ?? [],
  ports: s?.ports.length ? s.ports : [22, 3389],
  account_id: s?.account_id ?? null,
  site_id: s?.site_id ?? null,
  interval_hours: s?.interval_hours ?? NEVER,
});

export const sourcePayload = (v: SourceFormValues): SourcePayload => ({
  name: v.name.trim(),
  kind: v.kind,
  cidrs: v.kind === 'network' ? v.cidrs : [],
  ports: v.kind === 'network' ? v.ports : [],
  account_id: v.kind === 'accounts' ? v.account_id : null,
  site_id: v.kind === 'network' ? v.site_id : null,
  interval_hours: v.interval_hours === NEVER ? null : v.interval_hours,
  enabled: true,
});

export const ruleFormSchema = z
  .object({
    name: z.string().trim().min(2, 'At least 2 characters').max(120),
    position: z.number().int().min(0),
    enabled: z.boolean(),
    kind: z.enum(['target', 'account']),
    platform: z.string().nullable(),
    pattern: z.string().trim().min(1, 'Use * for all').max(255),
    privileged_only: z.boolean(),
    action: z.enum(['import', 'ignore']),
    safe_id: z.string().nullable(),
  })
  .refine((v) => v.kind !== 'account' || v.action !== 'import' || !!v.safe_id, {
    message: 'Choose the folder',
    path: ['safe_id'],
  });
export type RuleFormValues = z.infer<typeof ruleFormSchema>;

export const ruleFormValues = (r: Rule | null, nextPosition = 1): RuleFormValues => ({
  name: r?.name ?? '',
  position: r?.position ?? nextPosition,
  enabled: r?.enabled ?? true,
  kind: r?.kind ?? 'account',
  platform: r?.platform ?? null,
  pattern: r?.pattern ?? '*',
  privileged_only: r?.privileged_only ?? false,
  action: r?.action ?? 'import',
  safe_id: r?.safe_id ?? null,
});

export const rulePayload = (v: RuleFormValues): RulePayload => ({
  ...v,
  name: v.name.trim(),
  pattern: v.pattern.trim(),
  privileged_only: v.kind === 'account' && v.privileged_only,
  safe_id: v.kind === 'account' && v.action === 'import' ? v.safe_id : null,
});
