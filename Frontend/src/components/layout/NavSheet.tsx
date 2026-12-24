import { useMemo } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { getAccessibleSections, locate, VAULT_SECTION } from '@/constants/menuConfig';
import { useAuth } from '@/context/AuthContext';
import { Logo } from './Logo';
import { PanelLabel, PanelLink } from './PanelLink';
import { VaultPanel } from './VaultPanel';

/** The whole menu on a narrow screen: every area with its pages. */
export function NavSheet() {
  const { canAccess } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const sections = useMemo(() => getAccessibleSections(canAccess), [canAccess]);
  const { item } = locate(sections, pathname);
  return (
    <nav aria-label="Main" className="wx-nav flex min-h-full flex-col pb-6">
      <Logo onNav className="mx-6 mt-5 mb-2 h-10 w-24" />
      {sections.map((s) => (
        <div key={s.key} className="flex flex-col">
          {s.items.length > 1 || s.key === VAULT_SECTION ? <PanelLabel>{s.label}</PanelLabel> : null}
          {s.key === VAULT_SECTION ? (
            <VaultPanel />
          ) : (
            s.items.map((i) => (
              <PanelLink key={i.key} icon={i.icon} label={i.label} active={i.key === item?.key} onClick={() => navigate(i.key)} />
            ))
          )}
        </div>
      ))}
    </nav>
  );
}

export default NavSheet;
