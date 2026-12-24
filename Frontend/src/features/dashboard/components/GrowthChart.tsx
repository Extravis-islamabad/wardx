import { Tooltip } from 'antd';
import dayjs from 'dayjs';
import { SectionCard } from '@/components';
import type { DashboardActivity } from '@/services/dashboard-services';
import { ChartTable, Gridlines, niceTicks, useWidth } from './chartParts';

const HEIGHT = 160;
const TOP = 18;
const BASE = HEIGHT - 26;
const LEFT = 36;

/** Accounts in the vault at the end of each of the last months. */
export function GrowthChart({ data, loading }: { data?: DashboardActivity; loading: boolean }) {
  const [ref, width] = useWidth();
  const months = data?.months ?? [];
  const ticks = niceTicks(Math.max(0, ...months.map((m) => m.accounts)));
  const top = ticks[ticks.length - 1] ?? 1;
  const y = (v: number) => BASE - (v / top) * (BASE - TOP);
  const band = (width - LEFT) / Math.max(months.length, 1);
  const points = months.map((m, i) => ({ ...m, x: LEFT + band * (i + 0.5), y: y(m.accounts) }));
  const line = points.map((p) => `${p.x},${p.y}`).join('L');
  const first = points[0];
  const last = points[points.length - 1];

  return (
    <SectionCard
      title="Credentials over time"
      loading={loading}
      className="wx-surface"
      extra={<span className="text-[13px] text-(--muted-foreground)">By month added</span>}
    >
      <div ref={ref}>
        {width > 0 && first && last && (
          <svg width={width} height={HEIGHT} className="block" aria-hidden>
            <Gridlines ticks={ticks} y={y} left={LEFT} right={width} />
            <path d={`M${line}L${last.x},${BASE}L${first.x},${BASE}Z`} fill="var(--chart-1)" opacity={0.12} />
            <path d={`M${line}`} fill="none" stroke="var(--chart-1)" strokeWidth={2} strokeLinejoin="round" />
            <circle cx={last.x} cy={last.y} r={5} fill="var(--chart-1)" stroke="var(--card)" strokeWidth={2} />
            {points.map((p) => (
              <Tooltip key={p.month} title={`${dayjs(p.month).format('MMMM YYYY')}: ${p.accounts} credentials`}>
                <g className="group">
                  <rect x={p.x - band / 2} y={0} width={band} height={HEIGHT} fill="transparent" />
                  <line x1={p.x} x2={p.x} y1={TOP} y2={BASE} stroke="var(--muted-foreground)" className="opacity-0 group-hover:opacity-50" />
                  <text x={p.x} y={HEIGHT - 6} textAnchor="middle" fontSize={12} fill="var(--muted-foreground)">
                    {dayjs(p.month).format('MMM')}
                  </text>
                </g>
              </Tooltip>
            ))}
          </svg>
        )}
      </div>
      <ChartTable
        caption="Credentials in the vault by month"
        head={['Month', 'Credentials']}
        rows={months.map((m) => [dayjs(m.month).format('MMMM YYYY'), m.accounts])}
      />
    </SectionCard>
  );
}

export default GrowthChart;
