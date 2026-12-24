import dayjs from 'dayjs';
import relativeTime from 'dayjs/plugin/relativeTime';

dayjs.extend(relativeTime);

export const fmtTime = (iso: string | null | undefined) =>
  iso ? dayjs(iso).format('YYYY-MM-DD HH:mm:ss') : '—';

export const fromNow = (iso: string | null | undefined) => (iso ? dayjs(iso).fromNow() : '—');

const UNITS = ['bytes', 'KB', 'MB', 'GB'];
/** 1536 → "1.5 KB". */
export const fmtBytes = (n: number) => {
  const step = n < 1000 ? 0 : Math.min(UNITS.length - 1, Math.floor(Math.log10(n) / 3));
  return `${step ? (n / 1000 ** step).toFixed(1) : n} ${UNITS[step]}`;
};

export const isFuture = (iso: string) => dayjs(iso).isAfter(dayjs());
