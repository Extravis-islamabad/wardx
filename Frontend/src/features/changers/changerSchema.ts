import { z } from 'zod';
import type { ChangerPayload, PasswordChanger, ScriptLine } from '@/services/inventory-services';

const lineSchema = z.object({
  send: z.string().min(1, 'Required').max(500),
  wait: z.string().max(200),
  must_show: z.string().max(200),
});

export const changerFormSchema = z
  .object({
    name: z.string().trim().min(2, 'At least 2 characters').max(80),
    description: z.string().max(500),
    prompt_ends: z.string().trim().min(1, 'Required').max(6),
    // One per line.
    setup: z.string(),
    errors: z.string(),
    success: z.string(),
    change: z.array(lineSchema),
    reset: z.array(lineSchema),
    save: z.array(lineSchema),
    list_send: z.string().max(500),
    list_line: z.string().max(200),
    list_admin: z.string().max(200),
  })
  .refine((v) => v.change.length + v.reset.length > 0 || v.list_send.trim(), {
    path: ['change'],
    message: 'Write the steps for a change, a reset, or a list of accounts',
  })
  .refine((v) => !v.list_send.trim() || v.list_line.split('{username}').length === 2, {
    path: ['list_line'],
    message: 'Has {username} once',
  });

export type ChangerFormValues = z.infer<typeof changerFormSchema>;
export type LinesPart = 'change' | 'reset' | 'save';

export const EMPTY_LINE: ChangerFormValues['change'][number] = { send: '', wait: '', must_show: '' };

const linesIn = (lines: ScriptLine[]) =>
  lines.map((l) => ({ send: l.send, wait: l.wait ?? '', must_show: l.must_show ?? '' }));
const linesOut = (lines: ChangerFormValues['change']): ScriptLine[] =>
  // The first line is typed at the prompt.
  lines.map((l, i) => ({ send: l.send, wait: i > 0 ? text(l.wait) : null, must_show: text(l.must_show) }));
// Spaces at the ends are kept: "username bob " is not "username bobby".
const text = (value: string) => (value.trim() ? value : null);
const rows = (value: string) => value.split('\n').filter((row) => row.trim());

export const changerFormValues = (changer: PasswordChanger | null): ChangerFormValues => ({
  name: changer?.name ?? '',
  description: changer?.description ?? '',
  prompt_ends: changer?.script.prompt_ends ?? '>#$',
  setup: changer?.script.setup.join('\n') ?? '',
  errors: changer?.script.errors.join('\n') ?? '',
  success: changer?.script.success.join('\n') ?? '',
  change: linesIn(changer?.script.change ?? []),
  reset: linesIn(changer?.script.reset ?? []),
  save: linesIn(changer?.script.save ?? []),
  list_send: changer?.script.accounts?.send ?? '',
  list_line: changer?.script.accounts?.line ?? '',
  list_admin: changer?.script.accounts?.admin ?? '',
});

export const changerPayload = (v: ChangerFormValues): ChangerPayload => ({
  name: v.name,
  description: v.description.trim() || null,
  script: {
    prompt_ends: v.prompt_ends,
    setup: rows(v.setup),
    errors: rows(v.errors),
    success: rows(v.success),
    change: linesOut(v.change),
    reset: linesOut(v.reset),
    save: linesOut(v.save),
    accounts: v.list_send.trim() ? { send: v.list_send, line: v.list_line, admin: text(v.list_admin) } : null,
  },
});
