import { z } from 'zod';
import { describeAction } from '@/features/audit/describeAction';
import type { EventRule, EventRulePayload } from '@/services/event-rules-services';

const group = (label: string, actions: string[]) => ({
  label,
  options: actions.map((value) => ({ value, label: describeAction(value) })),
});

/** The events people most often want to hear about; any other action can be typed in. */
export const EVENT_OPTIONS = [
  group('Passwords', ['checkout.create', 'secret.reveal', 'secret.emergency_reveal', 'secret.app_fetch', 'secret.set']),
  group('Sessions', [
    'session.start',
    'session.command_blocked',
    'session.upload',
    'session.download',
    'session.terminate',
    'session.recording_view',
  ]),
  group('Sign-in and refusals', ['auth.login', 'auth.mfa', 'access.denied', 'action.failed']),
  group('Folders', ['safe.create', 'safe_member.add', 'safe_member.update', 'safe_member.remove', 'safe.policy_update']),
  group('People', ['user.create', 'user.update', 'user.grant', 'role.update']),
  group('Activity log', ['audit.export', 'report.download']),
];
export const eventLabel = (action: string) => (action.includes('*') ? action : describeAction(action));

export const OUTCOMES = [
  { value: 'any', label: 'Either' },
  { value: 'success', label: 'Worked' },
  { value: 'failure', label: 'Failed' },
];

export const eventRuleFormSchema = z
  .object({
    name: z.string().trim().min(2, 'At least 2 characters').max(120),
    enabled: z.boolean(),
    actions: z
      .array(z.string().regex(/^[a-z0-9_.*]+$/, 'Use action codes like session.start or session.*'))
      .min(1, 'Choose at least one event')
      .max(50),
    outcome: z.enum(['any', 'success', 'failure']),
    safe_id: z.string().nullable(),
    recipients: z.array(z.string()),
    webhook: z.boolean(),
    /** Empty while the saved address stays as it is. */
    webhook_url: z.string().trim(),
    has_webhook: z.boolean(),
    change_password: z.boolean(),
  })
  .superRefine((v, ctx) => {
    const need = (path: string, message: string) => ctx.addIssue({ code: 'custom', path: [path], message });
    if (v.webhook && v.webhook_url ? !/^https:\/\/\S+$/.test(v.webhook_url) : v.webhook && !v.has_webhook)
      need('webhook_url', 'Give an address that starts with https://');
    if (!v.recipients.length && !v.webhook && !v.change_password) need('recipients', 'Choose at least one thing to do');
  });
export type EventRuleFormValues = z.infer<typeof eventRuleFormSchema>;

export const eventRuleFormValues = (r: EventRule | null): EventRuleFormValues => ({
  name: r?.name ?? '',
  enabled: r?.enabled ?? true,
  actions: r?.actions ?? [],
  outcome: r?.outcome ?? 'any',
  safe_id: r?.safe_id ?? null,
  recipients: r?.recipients ?? [],
  webhook: !!r?.webhook_host,
  webhook_url: '',
  has_webhook: !!r?.webhook_host,
  change_password: r?.change_password ?? false,
});

export const eventRulePayload = (v: EventRuleFormValues): EventRulePayload => ({
  name: v.name.trim(),
  enabled: v.enabled,
  actions: v.actions,
  outcome: v.outcome === 'any' ? null : v.outcome,
  safe_id: v.safe_id,
  recipients: v.recipients,
  webhook_url: v.webhook ? v.webhook_url || null : '',
  change_password: v.change_password,
});
