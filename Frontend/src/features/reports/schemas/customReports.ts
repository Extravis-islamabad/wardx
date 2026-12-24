import type {
  ColumnType,
  FilterValue,
  ReportCell,
  ReportDataset,
  ReportDefinition,
  ReportFilter,
} from '@/services/reports-services';
import { fmtTime } from '@/utils/format';

export const NEW_REPORT = 'new';
export const COUNT = 'count';

export const localZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';

/** What a filter can ask of each type of column; the server knows the same list. */
export const OPERATORS: Record<ColumnType, { value: string; label: string }[]> = {
  text: [
    { value: 'is', label: 'is' },
    { value: 'is_not', label: 'is not' },
    { value: 'contains', label: 'contains' },
    { value: 'not_contains', label: 'does not contain' },
    { value: 'starts_with', label: 'starts with' },
    { value: 'empty', label: 'is empty' },
    { value: 'not_empty', label: 'is not empty' },
  ],
  number: [
    { value: 'at_least', label: 'is at least' },
    { value: 'at_most', label: 'is at most' },
    { value: 'is', label: 'is' },
    { value: 'is_not', label: 'is not' },
    { value: 'empty', label: 'is empty' },
    { value: 'not_empty', label: 'is not empty' },
  ],
  time: [
    { value: 'last_days', label: 'in the last … days' },
    { value: 'before_days', label: 'more than … days ago' },
    { value: 'empty', label: 'never' },
    { value: 'not_empty', label: 'at any time' },
  ],
  yes_no: [{ value: 'is', label: 'is' }],
  list: [
    { value: 'has', label: 'has' },
    { value: 'has_not', label: 'does not have' },
    { value: 'empty', label: 'is empty' },
    { value: 'not_empty', label: 'is not empty' },
  ],
};

export const needsValue = (op: string) => op !== 'empty' && op !== 'not_empty';

const FIRST_VALUE: Record<ColumnType, FilterValue> = { text: [], number: 0, time: 30, yes_no: true, list: '' };
export const newFilter = (column: string, type: ColumnType): ReportFilter => ({
  column,
  op: OPERATORS[type][0]!.value,
  value: FIRST_VALUE[type],
});

const isGiven = (value: FilterValue) =>
  Array.isArray(value) ? value.length > 0 : typeof value === 'string' ? !!value.trim() : value !== null;

/** What is still missing before a report can be shown, or null. */
export function problemOf(d: ReportDefinition): string | null {
  if (!d.columns.length) return 'Choose at least one column';
  if (d.filters.some((f) => needsValue(f.op) && !isGiven(f.value))) return 'Fill in every condition, or remove it';
  return null;
}

/** A report on everything in a dataset: its first columns, newest first. */
export const emptyDefinition = (dataset: ReportDataset): ReportDefinition => {
  const time = dataset.columns.find((c) => c.key === 'time');
  return {
    dataset: dataset.key,
    columns: dataset.columns
      .filter((c) => !['day', 'month', 'hour', 'username', 'details'].includes(c.key))
      .slice(0, 6)
      .map((c) => c.key),
    filters: time ? [{ column: 'time', op: 'last_days', value: 30 }] : [],
    count_alike: false,
    sort_by: null,
    descending: false,
    time_zone: localZone(),
  };
};

export const showCell = (type: ColumnType, value: ReportCell): string => {
  if (value === null || value === '') return '—';
  if (type === 'time') return fmtTime(String(value));
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (Array.isArray(value)) return value.join(', ') || '—';
  return typeof value === 'number' ? value.toLocaleString() : value;
};

interface Starter {
  name: string;
  description: string;
  definition: Omit<ReportDefinition, 'time_zone'>;
}

const starter = (
  name: string,
  description: string,
  dataset: string,
  columns: string[],
  filters: ReportFilter[],
  rest: Partial<ReportDefinition> = {},
): Starter => ({
  name,
  description,
  definition: { dataset, columns, filters, count_alike: false, sort_by: null, descending: false, ...rest },
});
const lastDays = (value: number, column = 'time'): ReportFilter => ({ column, op: 'last_days', value });

/** Ready-made reports to start from. */
export const STARTERS: Starter[] = [
  starter(
    'Old passwords',
    'Passwords nobody changed for 90 days',
    'accounts',
    ['account', 'target', 'folder', 'password_set', 'password_age', 'last_change'],
    [{ column: 'password_age', op: 'at_least', value: 90 }],
    { sort_by: 'password_age', descending: true },
  ),
  starter(
    'Credentials PAMX never changed',
    'Their password is still the one that was typed in',
    'accounts',
    ['account', 'target', 'platform', 'folder', 'created'],
    [{ column: 'last_changed', op: 'empty', value: null }],
  ),
  starter(
    'Failed password changes',
    'Changes that went wrong in the last 30 days',
    'events',
    ['time', 'person', 'action', 'folder', 'details'],
    [
      lastDays(30),
      { column: 'action', op: 'starts_with', value: ['rotation.'] },
      { column: 'outcome', op: 'is', value: ['failure'] },
    ],
  ),
  starter(
    'Failed sign-ins by address',
    'Where refused sign-ins came from',
    'events',
    ['source_ip', 'person'],
    [
      lastDays(30),
      { column: 'action', op: 'is', value: ['auth.login'] },
      { column: 'outcome', op: 'is', value: ['failure'] },
    ],
    { count_alike: true },
  ),
  starter(
    'Sessions per person',
    'Who worked on what in the last 30 days, and how often',
    'sessions',
    ['person', 'target', 'account'],
    [lastDays(30)],
    { count_alike: true },
  ),
  starter(
    'Night work',
    'Sessions that started between 22:00 and 06:00',
    'sessions',
    ['time', 'person', 'account', 'target', 'minutes'],
    [lastDays(30), { column: 'hour', op: 'is', value: ['22', '23', '00', '01', '02', '03', '04', '05'] }],
  ),
  starter(
    'Blocked commands',
    'Commands the policy stopped',
    'commands',
    ['time', 'person', 'target', 'command'],
    [lastDays(30), { column: 'verdict', op: 'contains', value: ['block'] }],
  ),
  starter(
    'Emergency access use',
    'Credentials opened in an emergency',
    'checkouts',
    ['time', 'person', 'account', 'target', 'reason'],
    [{ column: 'emergency', op: 'is', value: true }],
  ),
  starter(
    'Requests and their tickets',
    'What was asked for, and who decided',
    'requests',
    ['time', 'person', 'account', 'target', 'ticket', 'status', 'decided_by'],
    [lastDays(30)],
  ),
  starter(
    'People who stay away',
    'Active people without a sign-in for 90 days',
    'people',
    ['person', 'username', 'role', 'source', 'last_sign_in', 'days_away'],
    [
      { column: 'active', op: 'is', value: true },
      { column: 'days_away', op: 'at_least', value: 90 },
    ],
    { sort_by: 'days_away', descending: true },
  ),
  starter(
    'No second factor',
    'Active people who sign in with a password only',
    'people',
    ['person', 'username', 'email', 'role', 'source'],
    [
      { column: 'active', op: 'is', value: true },
      { column: 'mfa', op: 'is', value: false },
    ],
  ),
  starter(
    'Who may see passwords',
    'Members with that right, in every folder',
    'members',
    ['folder', 'member', 'member_type', 'may', 'set_on'],
    [{ column: 'may', op: 'has', value: 'retrieve' }],
  ),
];
