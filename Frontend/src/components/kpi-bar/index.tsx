import { Skeleton, Tooltip } from 'antd';
import type { CSSProperties } from 'react';
import { useNavigate } from 'react-router-dom';

/** What a KPI's number means for the operator; drives its colour. */
export enum KpiTone {
  DEFAULT = 'default',
  SUCCESS = 'success',
  WARNING = 'warning',
  DANGER = 'danger',
}

export interface KpiItem {
  label: string;
  value?: number | string | null;
  loading?: boolean;
  tone?: KpiTone;
  /** Short line under the number. */
  note?: string;
  /** Shown on hover — what the number counts. */
  hint?: string;
  /** Route to open on click. */
  to?: string;
}

const TONE_CLASS: Record<KpiTone, { value: string }> = {
  [KpiTone.DEFAULT]: { value: 'text-(--foreground)' },
  [KpiTone.SUCCESS]: { value: 'text-(--success-text)' },
  [KpiTone.WARNING]: { value: 'text-(--warning-text)' },
  [KpiTone.DANGER]: { value: 'text-(--error-text)' },
};

/** Tone a count: a problem colour only when there is something to look at. */
export const toneIf = (count: number | null | undefined, tone: KpiTone): KpiTone =>
  count ? tone : KpiTone.DEFAULT;

const MAX_PER_ROW = 7;

/** The page's KPI cards. The first one, the page's headline, is filled. `perRow` fixes the columns. */
export const KpiBar = ({ items, perRow }: { items: KpiItem[]; perRow?: number }) => {
  const navigate = useNavigate();
  const columns = perRow ?? (items.length > MAX_PER_ROW ? Math.ceil(items.length / 2) : items.length);
  return (
    <div className="wx-kpis h-full" style={{ '--kpi-columns': columns } as CSSProperties}>
      {items.map((k, index) => {
        const lead = index === 0;
        const tone = TONE_CLASS[k.tone ?? KpiTone.DEFAULT];
        const surface = lead ? 'bg-(--kpi-lead)' : `bg-(--card) ${k.to ? 'hover:bg-(--muted)' : ''}`;
        const quiet = lead ? 'text-(--kpi-lead-muted)' : 'text-(--muted-foreground)';
        const tile = (
          <div
            key={k.label}
            role={k.to ? 'link' : undefined}
            tabIndex={k.to ? 0 : undefined}
            onClick={k.to ? () => navigate(k.to as string) : undefined}
            onKeyDown={k.to ? (e) => e.key === 'Enter' && navigate(k.to as string) : undefined}
            className={`wx-surface flex min-w-0 flex-col justify-between gap-1 rounded-xl px-4 py-3.5 ${surface} ${k.to ? 'cursor-pointer' : ''}`}
          >
            <span className={`text-sm leading-snug ${quiet}`}>{k.label}</span>
            {k.loading ? (
              <Skeleton.Input active size="small" className="!h-8 !w-12 !min-w-0" />
            ) : (
              <span
                className={`truncate leading-8 font-semibold ${String(k.value ?? '').length > 6 ? 'text-lg' : 'text-[28px]'} ${lead ? 'text-(--kpi-lead-text)' : tone.value}`}
              >
                {k.value ?? '—'}
              </span>
            )}
            {k.note ? (
              <span className={`truncate text-[13px] font-semibold ${lead ? 'text-(--kpi-lead-text)' : 'text-(--muted-foreground)'}`}>
                {k.note}
              </span>
            ) : null}
          </div>
        );
        return k.hint ? (
          <Tooltip key={k.label} title={k.hint}>
            {tile}
          </Tooltip>
        ) : (
          tile
        );
      })}
    </div>
  );
};

export default KpiBar;
