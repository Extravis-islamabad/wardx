import { SectionCard } from '@/components';
import { coverageOf } from '@/features/dashboard/coverage';
import type { DashboardSummary } from '@/services/dashboard-services';

const RADIUS = 82;
const LENGTH = Math.PI * RADIUS;
const ARC = `M${-RADIUS},0A${RADIUS},${RADIUS} 0 0 1 ${RADIUS},0`;

/** The share of credentials whose password is stored in the vault, as a gauge. */
export function CoverageCard({ data, loading }: { data?: DashboardSummary; loading: boolean }) {
  const { total, stored, percent } = coverageOf(data);
  return (
    <SectionCard title="Passwords stored" loading={loading} className="wx-surface">
      <div className="flex flex-col items-center">
        <svg viewBox="-100 -94 200 104" className="w-full max-w-56" aria-hidden>
          <path d={ARC} fill="none" stroke="var(--chart-grid)" strokeWidth={10} strokeLinecap="round" />
          {stored > 0 && (
            <path
              d={ARC}
              fill="none"
              stroke="var(--chart-1)"
              strokeWidth={10}
              strokeLinecap="round"
              strokeDasharray={`${(stored / total) * LENGTH} ${LENGTH * 2}`}
            />
          )}
          <text textAnchor="middle" y={-14} fontSize={34} fontWeight={600} fill="var(--foreground)">
            {percent === null ? '—' : `${percent}%`}
          </text>
        </svg>
        <div className="mt-1 text-center text-[13px] text-(--muted-foreground)">
          {total ? `${stored} of ${total} credentials` : 'No credentials yet'}
        </div>
      </div>
    </SectionCard>
  );
}

export default CoverageCard;
