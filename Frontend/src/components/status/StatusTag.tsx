import { forwardRef, type HTMLAttributes } from 'react';
import { Tag } from 'antd';
import { StatusVariant, statusVariantOf } from '@/constants/enums/status';

type StatusTagProps = {
  label: string;
  variant?: StatusVariant;
};

const BASE = '!m-0 !px-2.5 !py-0 !rounded-full !shadow-none';

const classNames: Record<StatusVariant, string> = {
  [StatusVariant.SUCCESS]: `${BASE} wx-tint [--tint:var(--success)] !text-(--success-text)`,
  [StatusVariant.DANGER]: `${BASE} wx-tint [--tint:var(--error)] !text-(--error-text)`,
  [StatusVariant.WARNING]: `${BASE} wx-tint [--tint:var(--warning)] !text-(--warning-text)`,
  [StatusVariant.INFO]: `${BASE} wx-tint [--tint:var(--info)] !text-(--info-text)`,
  [StatusVariant.PRIMARY]: `${BASE} !bg-(--pill-bg) !border-(--pill-border) !text-(--pill-text)`,
  [StatusVariant.NEUTRAL]: `${BASE} !bg-(--status-neutral) !border-(--status-neutral) !text-(--status-on-neutral)`,
  [StatusVariant.OUTLINE]: `${BASE} !bg-transparent !border-(--border) !text-(--foreground)`,
};

/** Every chip in the console. Without a variant, the label is read as an API status word. */
const StatusTag = forwardRef<HTMLSpanElement, StatusTagProps & Omit<HTMLAttributes<HTMLSpanElement>, 'children'>>(
  ({ label, variant, ...domProps }, ref) => (
    <Tag ref={ref} {...domProps} className={classNames[variant ?? statusVariantOf(label)]}>
      {label}
    </Tag>
  ),
);

StatusTag.displayName = 'StatusTag';

export default StatusTag;
