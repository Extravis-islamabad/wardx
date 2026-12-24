import { MenuFoldOutlined, MenuOutlined, MenuUnfoldOutlined, MoonOutlined, SunOutlined } from '@ant-design/icons';
import { Button, Tooltip } from 'antd';
import { useEffect, useMemo, useRef } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ROUTES } from '@/constants/enums/routes';
import { ThemeMode } from '@/constants/enums/theme';
import { getAccessibleSections, locate, VAULT_SECTION } from '@/constants/menuConfig';
import { useAuth } from '@/context/AuthContext';
import { NotificationBell } from '@/features/notify/components';
import { useTheme } from '@/theme';
import { AccountMenu } from './AccountMenu';
import { GlobalSearch } from './GlobalSearch';
import { VaultTrail } from './VaultTrail';

/** The pages of the open area; a tab says on hover what one does there. */
function AreaTabs() {
  const { canAccess } = useAuth();
  const { pathname } = useLocation();
  const sections = useMemo(() => getAccessibleSections(canAccess), [canAccess]);
  const { section, item } = locate(sections, pathname);
  const row = useRef<HTMLElement>(null);

  // On a narrow screen the row scrolls: keep the open tab in it.
  useEffect(() => {
    const open = row.current?.querySelector<HTMLElement>('[aria-current]');
    if (row.current && open) row.current.scrollLeft = open.offsetLeft - row.current.offsetLeft - 24;
  }, [pathname]);

  if (section?.key === VAULT_SECTION) return <VaultTrail />;
  if (!section) {
    return <span className="text-sm font-semibold">{pathname === ROUTES.SECURITY ? 'My security' : 'PAMX'}</span>;
  }
  if (section.items.length < 2) return <span className="text-sm font-semibold">{section.label}</span>;
  return (
    <nav ref={row} aria-label={section.label} className="wx-tabs">
      {section.items.map((i) => (
        <Tooltip key={i.key} title={i.hint} mouseEnterDelay={0.4} placement="bottom">
          <Link to={i.key} aria-current={i.key === item?.key ? 'page' : undefined} className="wx-tab">
            {i.label}
          </Link>
        </Tooltip>
      ))}
    </nav>
  );
}

interface TopBarProps {
  wide: boolean;
  onMenu: () => void;
  /** The vault's folders beside the page: whether they are shown, or null where there are none. */
  panelShown: boolean | null;
  onPanel: () => void;
}

/** Over every page: the area's pages, search, notifications, theme and the signed-in person. */
export function TopBar({ wide, onMenu, panelShown, onPanel }: TopBarProps) {
  const { mode, toggle } = useTheme();
  const dark = mode === ThemeMode.DARK;
  return (
    <header className="wx-topbar sticky top-0 z-20 px-4 lg:px-6">
      <div className="flex h-15 items-center gap-2">
        {!wide && <Button type="text" aria-label="Show menu" icon={<MenuOutlined />} onClick={onMenu} />}
        {wide && panelShown !== null && (
          <Tooltip title={panelShown ? 'Hide folders' : 'Show folders'}>
            <Button
              type="text"
              aria-label={panelShown ? 'Hide folders' : 'Show folders'}
              icon={panelShown ? <MenuFoldOutlined /> : <MenuUnfoldOutlined />}
              onClick={onPanel}
            />
          </Tooltip>
        )}
        <div className="min-w-0 flex-1">{wide && <AreaTabs />}</div>
        <GlobalSearch className="w-36 sm:w-56 xl:w-64" />
        <NotificationBell />
        <Tooltip title={dark ? 'Light theme' : 'Dark theme'}>
          <Button type="text" aria-label="Toggle theme" icon={dark ? <SunOutlined /> : <MoonOutlined />} onClick={toggle} />
        </Tooltip>
        <AccountMenu />
      </div>
      {!wide && (
        <div className="min-w-0 pb-2">
          <AreaTabs />
        </div>
      )}
    </header>
  );
}

export default TopBar;
