import type { ReactNode } from 'react';

interface PanelLinkProps {
  icon: ReactNode;
  label: string;
  active: boolean;
  onClick: () => void;
}

/** One entry of the left panel. */
export const PanelLink = ({ icon, label, active, onClick }: PanelLinkProps) => (
  <button
    type="button"
    aria-current={active ? 'page' : undefined}
    onClick={onClick}
    className={`mx-2 mb-0.5 flex h-8 cursor-pointer items-center gap-2.5 rounded border-0 px-2.5 text-left text-xs ${
      active
        ? 'bg-(--primary) font-semibold text-(--primary-foreground)'
        : 'bg-transparent text-(--foreground) hover:bg-(--muted)'
    }`}
  >
    {icon}
    <span className="truncate">{label}</span>
  </button>
);

export const PanelLabel = ({ children }: { children: ReactNode }) => (
  <div className="px-4 pt-3 pb-1 text-[11px] font-semibold text-(--muted-foreground)">{children}</div>
);
