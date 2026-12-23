import { useCallback, useState, type ReactNode } from 'react';

/** The y-axis: a round top at or above `max`, split into even whole-number steps. */
export function niceTicks(max: number): number[] {
  const target = Math.max(max, 4) / 4;
  const power = 10 ** Math.floor(Math.log10(target));
  const step = Math.max(1, [1, 2, 5, 10].map((m) => m * power).find((s) => s >= target) ?? target);
  return Array.from({ length: Math.ceil(Math.max(max, 1) / step) + 1 }, (_, i) => i * step);
}

/** A callback ref and the element's current width, so SVG text is never stretched. */
export function useWidth(): [(_el: HTMLElement | null) => void | (() => void), number] {
  const [width, setWidth] = useState(0);
  const [observer] = useState(
    () => new ResizeObserver((entries) => setWidth(Math.floor(entries[0]?.contentRect.width ?? 0))),
  );
  const ref = useCallback(
    (el: HTMLElement | null) => {
      observer.disconnect();
      if (el) observer.observe(el);
    },
    [observer],
  );
  return [ref, width];
}

export const Swatch = ({ color, children }: { color: string; children: ReactNode }) => (
  <span className="inline-flex items-center gap-2">
    <span aria-hidden className="h-3 w-3 shrink-0" style={{ background: color }} />
    {children}
  </span>
);

/** The same numbers as a table, for screen readers. */
export const ChartTable = ({ caption, head, rows }: { caption: string; head: string[]; rows: (string | number)[][] }) => (
  <table className="sr-only">
    <caption>{caption}</caption>
    <thead>
      <tr>
        {head.map((h) => (
          <th key={h} scope="col">
            {h}
          </th>
        ))}
      </tr>
    </thead>
    <tbody>
      {rows.map((r) => (
        <tr key={String(r[0])}>
          {r.map((c, i) => (
            <td key={head[i]}>{c}</td>
          ))}
        </tr>
      ))}
    </tbody>
  </table>
);

export const Gridlines = ({ ticks, y, left, right }: { ticks: number[]; y: (_v: number) => number; left: number; right: number }) => (
  <g>
    {ticks.map((t) => (
      <g key={t}>
        <line x1={left} x2={right} y1={y(t)} y2={y(t)} stroke="var(--chart-grid)" />
        <text x={left - 8} y={y(t) + 4} textAnchor="end" fontSize={12} fill="var(--muted-foreground)">
          {t.toLocaleString()}
        </text>
      </g>
    ))}
  </g>
);
