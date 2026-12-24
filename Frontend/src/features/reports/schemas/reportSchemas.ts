import dayjs from 'dayjs';
import { z } from 'zod';
import type { Frequency, ReportKind, Schedule, SchedulePayload } from '@/services/reports-services';

export const REPORT_KINDS: { value: ReportKind; label: string; hint: string }[] = [
  { value: 'activity', label: 'All activity', hint: 'Every change, sign-in and refusal in the period.' },
  { value: 'credential_use', label: 'Password use', hint: 'Who used or saw which credential in the period.' },
  { value: 'folder_access', label: 'Folder access', hint: 'Who may do what in each folder, as it is that day.' },
  { value: 'custom', label: 'One of your own', hint: 'A report saved under Custom reports, as it is at that moment.' },
  { value: 'passwords', label: 'Password health', hint: 'Age, last change and last check of every password.' },
];
export const kindLabel = (kind: ReportKind) => REPORT_KINDS.find((k) => k.value === kind)?.label ?? kind;

export const FREQUENCIES: { value: Frequency; label: string }[] = [
  { value: 'daily', label: 'Every day' },
  { value: 'weekly', label: 'Every week' },
  { value: 'monthly', label: 'Every month' },
];
export const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'].map(
  (label, value) => ({ value, label }),
);
export const MONTH_DAYS = Array.from({ length: 28 }, (_, i) => ({ value: i + 1, label: `Day ${i + 1}` }));
const clock = (hour: number) => `${String(hour).padStart(2, '0')}:00`;
export const HOURS = Array.from({ length: 24 }, (_, hour) => ({ value: hour, label: clock(hour) }));

const here = () => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';

export const scheduleFormSchema = z
  .object({
  name: z.string().trim().min(2, 'At least 2 characters').max(120),
  kind: z.enum(['activity', 'credential_use', 'folder_access', 'passwords', 'custom']),
  custom_id: z.string().nullable(),
  frequency: z.enum(['daily', 'weekly', 'monthly']),
  hour: z.number(),
  weekday: z.number(),
  month_day: z.number(),
  time_zone: z.string(),
  enabled: z.boolean(),
  recipients: z.array(z.string()),
  })
  .refine((v) => v.kind !== 'custom' || !!v.custom_id, { message: 'Choose a report', path: ['custom_id'] });
export type ScheduleFormValues = z.infer<typeof scheduleFormSchema>;

export const scheduleFormValues = (s: Schedule | null): ScheduleFormValues => ({
  name: s?.name ?? '',
  kind: s?.kind ?? 'activity',
  custom_id: s?.custom_id ?? null,
  frequency: s?.frequency ?? 'weekly',
  hour: s?.hour ?? 8,
  weekday: s?.weekday ?? 0,
  month_day: s?.month_day ?? 1,
  time_zone: s?.time_zone ?? here(),
  enabled: s?.enabled ?? true,
  recipients: s?.recipients ?? [],
});

export const schedulePayload = (v: ScheduleFormValues): SchedulePayload => ({
  ...v,
  name: v.name.trim(),
  custom_id: v.kind === 'custom' ? v.custom_id : null,
});

/** "Every week on Monday, 08:00" */
export function describeSchedule(s: SchedulePayload): string {
  const day =
    s.frequency === 'weekly'
      ? ` on ${WEEKDAYS[s.weekday]?.label ?? ''}`
      : s.frequency === 'monthly'
        ? ` on day ${s.month_day}`
        : '';
  const zone = s.time_zone === here() ? '' : ` (${s.time_zone})`;
  return `${FREQUENCIES.find((f) => f.value === s.frequency)?.label ?? ''}${day}, ${clock(s.hour)}${zone}`;
}

/** The days a file covers; reports without a period say how things were at that moment. */
export function describePeriod(from: string | null, to: string): string {
  if (!from) return `As of ${dayjs(to).format('YYYY-MM-DD HH:mm')}`;
  const first = dayjs(from).format('YYYY-MM-DD');
  const last = dayjs(to).subtract(1, 'second').format('YYYY-MM-DD');
  return first === last ? first : `${first} to ${last}`;
}
