import type { ReactNode } from 'react';

interface PanelLinkProps {
  icon: ReactNode;
  label: string;
  active: boolean;
  onClick: () => void;
}

/** A page inside the open area, indented under it in the sidebar. */
export const PanelLink = ({ icon, label, active, onClick }: PanelLinkProps) => (
  <button
    type="button"
    aria-current={active ? 'page' : undefined}
    onClick={onClick}
    className={`mr-4 mb-0.5 ml-8 flex h-8 cursor-pointer items-center gap-2.5 rounded border-0 px-2.5 text-left text-[13px] hover:bg-(--nav-hover-bg) hover:text-(--nav-foreground) ${
      active
        ? 'bg-(--nav-hover-bg) font-semibold text-(--nav-foreground)'
        : 'bg-transparent text-(--nav-item-color)'
    }`}
  >
    {icon}
    <span className="truncate">{label}</span>
  </button>
);

export const PanelLabel = ({ children }: { children: ReactNode }) => (
  <div className="pt-3 pr-4 pb-1 pl-10 text-xs font-semibold text-(--nav-item-color)">{children}</div>
);
