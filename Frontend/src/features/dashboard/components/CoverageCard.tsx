import { SectionCard } from '@/components';
import { coverageOf } from '@/features/dashboard/coverage';
import type { DashboardSummary } from '@/services/dashboard-services';
import { Swatch } from './chartParts';

const RADIUS = 70;
const LENGTH = 2 * Math.PI * RADIUS;
const GAP = 2;

/** The share of accounts whose password is stored in the vault. */
export function CoverageCard({ data, loading }: { data?: DashboardSummary; loading: boolean }) {
  const { total, missing, stored, percent } = coverageOf(data);
  const storedLength = total ? (stored / total) * LENGTH : 0;
  const both = stored > 0 && missing > 0;
  const arc = (length: number, offset: number, color: string) =>
    length > 0 && (
      <circle
        r={RADIUS}
        fill="none"
        stroke={color}
        strokeWidth={20}
        strokeDasharray={`${Math.max(length - (both ? GAP : 0), 1)} ${LENGTH}`}
        strokeDashoffset={-offset}
      />
    );
  const rows = [
    { color: 'var(--chart-1)', label: 'Password stored', value: stored },
    { color: 'var(--chart-2)', label: 'No password yet', value: missing },
  ];

  return (
    <SectionCard title="Password coverage" loading={loading} className="wx-surface h-full">
      <div className="flex flex-col items-center gap-3 pt-2">
        <svg width={170} height={170} viewBox="-85 -85 170 170" aria-hidden>
          <circle r={RADIUS} fill="none" stroke="var(--chart-grid)" strokeWidth={20} opacity={total ? 0 : 1} />
          <g transform="rotate(-90)">
            {arc(storedLength, 0, 'var(--chart-1)')}
            {arc(LENGTH - storedLength, storedLength, total ? 'var(--chart-2)' : 'none')}
          </g>
          <text textAnchor="middle" y={11} fontSize={32} fontWeight={600} fill="var(--foreground)">
            {percent === null ? '—' : `${percent}%`}
          </text>
        </svg>
        <div className="text-center text-[13px] text-(--muted-foreground)">
          {total ? `${stored} of ${total} accounts have a stored password` : 'No accounts yet'}
        </div>
      </div>
      <dl className="mt-4 mb-0">
        {rows.map((r) => (
          <div key={r.label} className="flex items-center justify-between border-t border-(--border) py-3 text-sm">
            <dt>
              <Swatch color={r.color}>{r.label}</Swatch>
            </dt>
            <dd className="m-0 font-semibold">{r.value}</dd>
          </div>
        ))}
      </dl>
    </SectionCard>
  );
}

export default CoverageCard;
