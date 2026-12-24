import { Tooltip } from 'antd';
import dayjs from 'dayjs';
import { SectionCard } from '@/components';
import type { DashboardActivity } from '@/services/dashboard-services';
import { ChartTable, Gridlines, niceTicks, Swatch, useWidth } from './chartParts';

const HEIGHT = 190;
const TOP = 10;
const BASE = HEIGHT - 26;
const LEFT = 36;
const GAP = 2;

/** A column with a rounded top standing square on the baseline. */
const column = (x: number, w: number, top: number) => {
  const r = Math.min(4, BASE - top);
  return `M${x},${BASE}V${top + r}q0,${-r} ${r},${-r}h${w - 2 * r}q${r},0 ${r},${r}V${BASE}Z`;
};

/** Check-outs and sessions started in each of the last weeks. */
export function ActivityChart({ data, loading }: { data?: DashboardActivity; loading: boolean }) {
  const [ref, width] = useWidth();
  const weeks = data?.weeks ?? [];
  const ticks = niceTicks(Math.max(0, ...weeks.flatMap((w) => [w.checkouts, w.sessions])));
  const top = ticks[ticks.length - 1] ?? 1;
  const y = (v: number) => BASE - (v / top) * (BASE - TOP);
  const band = (width - LEFT) / Math.max(weeks.length, 1);
  const bar = Math.min(24, Math.max(6, band / 4));
  const label = (start: string, i: number) => (i === weeks.length - 1 ? 'This week' : dayjs(start).format('MMM D'));

  return (
    <SectionCard
      title={data?.own_only ? 'Your weekly use' : 'Use per week'}
      loading={loading}
      className="wx-surface"
      extra={<span className="text-[13px] text-(--muted-foreground)">Last {weeks.length} weeks</span>}
    >
      <div className="mb-3 flex flex-wrap gap-4 text-[13px] text-(--muted-foreground)">
        <Swatch color="var(--chart-2)">Credentials used</Swatch>
        <Swatch color="var(--chart-1)">Sessions</Swatch>
      </div>
      <div ref={ref}>
        {width > 0 && (
          <svg width={width} height={HEIGHT} className="block" aria-hidden>
            <Gridlines ticks={ticks} y={y} left={LEFT} right={width} />
            {weeks.map((w, i) => {
              const x = LEFT + band * i;
              const mid = x + band / 2;
              return (
                <Tooltip
                  key={w.week_start}
                  title={
                    <>
                      <div>Week of {dayjs(w.week_start).format('MMM D')}</div>
                      <div>
                        <b>{w.checkouts}</b> used
                      </div>
                      <div>
                        <b>{w.sessions}</b> sessions
                      </div>
                    </>
                  }
                >
                  <g className="hover:opacity-80">
                    <rect x={x} y={0} width={band} height={HEIGHT} fill="transparent" />
                    {w.checkouts > 0 && <path d={column(mid - bar - GAP / 2, bar, y(w.checkouts))} fill="var(--chart-2)" />}
                    {w.sessions > 0 && <path d={column(mid + GAP / 2, bar, y(w.sessions))} fill="var(--chart-1)" />}
                    <text x={mid} y={HEIGHT - 6} textAnchor="middle" fontSize={band < 60 ? 10 : 12} fill="var(--muted-foreground)">
                      {label(w.week_start, i)}
                    </text>
                  </g>
                </Tooltip>
              );
            })}
          </svg>
        )}
      </div>
      <ChartTable
        caption="Credentials used and sessions per week"
        head={['Week', 'Credentials used', 'Sessions']}
        rows={weeks.map((w) => [w.week_start, w.checkouts, w.sessions])}
      />
    </SectionCard>
  );
}

export default ActivityChart;
