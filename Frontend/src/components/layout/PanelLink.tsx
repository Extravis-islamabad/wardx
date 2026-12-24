import type { ReactNode } from 'react';

interface PanelLinkProps {
  icon: ReactNode;
  label: string;
  active: boolean;
  onClick: () => void;
}

/** A page inside the open area, in the menu. */
export const PanelLink = ({ icon, label, active, onClick }: PanelLinkProps) => (
  <button
    type="button"
    aria-current={active ? 'page' : undefined}
    onClick={onClick}
    className={`mx-3 mb-0.5 flex h-9 cursor-pointer items-center gap-2.5 rounded-lg border border-solid px-2.5 text-left text-[13px] hover:bg-(--nav-hover-bg) hover:text-(--nav-foreground) ${
      active
        ? 'border-(--nav-divider) bg-(--nav-selected-bg) font-semibold text-(--nav-foreground)'
        : 'border-transparent bg-transparent text-(--nav-item-color)'
    }`}
  >
    {icon}
    <span className="truncate">{label}</span>
  </button>
);

export const PanelLabel = ({ children }: { children: ReactNode }) => (
  <div className="px-5.5 pt-4 pb-1.5 text-xs font-semibold text-(--nav-item-color)">{children}</div>
);
