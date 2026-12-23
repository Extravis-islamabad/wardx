import type { ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { Card, Flex } from 'antd';
import { usePageHeadingSlot } from '@/components/layout/PageHeadingSlot';
import PageTitle from '@/components/page-title';
import Text from '@/components/text';

interface PageShellProps {
  /** Page heading, rendered as the `h1` in the page header. */
  title?: ReactNode;
  /** Subtitle under the heading. */
  description?: ReactNode;
  /** Right-aligned action bar — buttons, search, a segmented control. */
  actions?: ReactNode;
  /** The page's KPI cards (`KpiBar`), set above the content. */
  kpis?: ReactNode;
  /** Gap between top-level content blocks, in px. */
  gap?: number;
  /** Skip the Card frame: Login, and pages that lay out their own cards (Dashboard). */
  bare?: boolean;
  className?: string;
  children: ReactNode;
}

/** The page header: title over its description, with the page's actions on the right. */
const PageHeader = ({ title, description, actions }: { title: ReactNode; description?: ReactNode; actions?: ReactNode }) => (
  <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
    <div className="max-w-3xl min-w-0">
      <Text as="h1" variant="page">
        {title}
      </Text>
      {description ? (
        <Text as="div" variant="body_sm" className="mt-1 text-(--muted-foreground)!">
          {description}
        </Text>
      ) : null}
    </div>
    {actions ? (
      <Flex align="center" justify="flex-end" gap={8} wrap className="wx-page-actions grow">
        {actions}
      </Flex>
    ) : null}
  </div>
);

/**
 * The canonical page root. Inside the console layout the title and actions sit in the
 * page header, the KPI cards on the background, and the content in a Card below them.
 */
export const PageShell = ({
  title,
  description,
  actions,
  kpis,
  gap = 16,
  bare = false,
  className = '',
  children,
}: PageShellProps) => {
  const headingSlot = usePageHeadingSlot();
  const inHeader = Boolean(headingSlot && title);

  const body = (
    <Flex vertical gap={gap} className="min-w-0">
      {!inHeader && (title || actions) ? (
        <PageTitle title={title ?? ''} description={description} actions={actions} />
      ) : null}
      {children}
    </Flex>
  );

  return (
    <div className="wx-page-enter min-w-0">
      {inHeader && headingSlot
        ? createPortal(<PageHeader title={title} description={description} actions={actions} />, headingSlot)
        : null}
      {kpis ? <div className="mb-5">{kpis}</div> : null}
      {bare ? (
        <div className={`min-w-0 ${className}`}>{body}</div>
      ) : (
        <Card className={`wx-surface min-w-0 ${className}`}>{body}</Card>
      )}
    </div>
  );
};

export default PageShell;
