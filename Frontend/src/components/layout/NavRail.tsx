import { Tooltip } from 'antd';
import { useMemo } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ROUTES } from '@/constants/enums/routes';
import { getAccessibleSections, landingRoute, locate } from '@/constants/menuConfig';
import { useAuth } from '@/context/AuthContext';
import { Logo } from './Logo';

/** The menu: one entry per area, always named. Its pages are the tabs of the top bar. */
export function NavRail() {
  const { canAccess } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const sections = useMemo(() => getAccessibleSections(canAccess), [canAccess]);
  const here = locate(sections, pathname).section?.key;

  return (
    <div className="flex min-h-full flex-col items-center gap-1 pb-3">
      <button
        type="button"
        aria-label="PAMX, home"
        onClick={() => navigate(landingRoute(canAccess))}
        className="flex h-15 cursor-pointer items-center border-0 bg-transparent p-0"
      >
        <Logo onNav className="h-8 w-auto" />
      </button>
      <nav aria-label="Main" className="flex w-full flex-col items-center gap-1">
        {sections.map((s, i) => (
          <div key={s.key} className={`w-full px-1 ${s.apart && i > 0 ? 'mt-1 border-0 border-t border-solid border-(--nav-divider) pt-2' : ''}`}>
            <Tooltip title={s.hint} placement="right" mouseEnterDelay={0.4}>
              <button
                type="button"
                aria-current={s.key === here ? 'true' : undefined}
                onClick={() => navigate(s.items[0]?.key ?? ROUTES.HOME)}
                className={`flex w-full cursor-pointer flex-col items-center gap-1 border-0 bg-transparent px-0 py-1 text-[11px] leading-[1.15] hover:text-(--nav-foreground) ${
                  s.key === here ? 'font-semibold text-(--nav-foreground)' : 'text-(--nav-item-color)'
                }`}
              >
                <span className="wx-rail-icon">{s.icon}</span>
                <span className="text-center">{s.label}</span>
              </button>
            </Tooltip>
          </div>
        ))}
      </nav>
    </div>
  );
}

export default NavRail;
