import {
  LockOutlined,
  LogoutOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  MoonOutlined,
  SafetyCertificateOutlined,
  SunOutlined,
} from '@ant-design/icons';
import { Avatar, Button, Drawer, Dropdown, Grid, Layout, Tooltip } from 'antd';
import { useEffect, useMemo, useState } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import StatusTag from '@/components/status/StatusTag';
import SuspenseBoundary from '@/components/SuspenseBoundary';
import Text from '@/components/text';
import { PageHeadingSlotContext } from './PageHeadingSlot';
import { PanelLabel, PanelLink } from './PanelLink';
import { VaultPanel } from './VaultPanel';
import { getAccessibleSections, locate, VAULT_SECTION } from '@/constants/menuConfig';
import { ROUTES } from '@/constants/enums/routes';
import { StatusVariant } from '@/constants/enums/status';
import { ThemeMode } from '@/constants/enums/theme';
import { useAuth } from '@/context/AuthContext';
import { NotificationBell } from '@/features/notify/components';
import { useTheme } from '@/theme';

enum UserMenuKey {
  SECURITY = 'security',
  LOGOUT = 'logout',
}

const PANEL_STORAGE_KEY = 'wardx.panel.hidden';
const PANEL_WIDTH = 232;

const readHidden = (): boolean => {
  try {
    return localStorage.getItem(PANEL_STORAGE_KEY) === '1';
  } catch {
    return false;
  }
};

/** Areas across the top; the open area's pages (or the vault's folders) in a panel on the left. */
export function BaseLayout() {
  const { user, logout, canAccess } = useAuth();
  const { mode, toggle } = useTheme();
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const wide = Grid.useBreakpoint().lg ?? true;
  const sections = useMemo(() => getAccessibleSections(canAccess), [canAccess]);
  const { section, item } = locate(sections, pathname);
  const [hidden, setHidden] = useState(readHidden);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [headingSlot, setHeadingSlot] = useState<HTMLDivElement | null>(null);

  useEffect(() => {
    try {
      localStorage.setItem(PANEL_STORAGE_KEY, hidden ? '1' : '0');
    } catch {
      // Not persisted; fine.
    }
  }, [hidden]);

  // On a narrow screen the panel is a sheet: choosing something closes it.
  useEffect(() => setSheetOpen(false), [pathname, search]);

  const isVault = section?.key === VAULT_SECTION;
  const hasPanel = isVault || (section?.items.length ?? 0) > 1;
  const panelShown = wide ? !hidden : sheetOpen;
  const panel = section && hasPanel && (
    <nav aria-label={section.label} className="flex flex-col py-2">
      {isVault ? (
        <VaultPanel />
      ) : (
        <>
          <PanelLabel>{section.label}</PanelLabel>
          {section.items.map((i) => (
            <PanelLink
              key={i.key}
              icon={i.icon}
              label={i.label}
              active={i.key === item?.key}
              onClick={() => navigate(i.key)}
            />
          ))}
        </>
      )}
    </nav>
  );

  return (
    <Layout className="!min-h-screen">
      <header className="sticky top-0 z-20 flex h-12 items-stretch gap-1 bg-(--nav-background) pr-3 pl-4 text-(--nav-item-color)">
        <div className="flex shrink-0 items-center gap-2 pr-3">
          <SafetyCertificateOutlined className="text-lg text-(--nav-accent)!" />
          <Text as="span" variant="h3" className="hidden font-bold! text-(--nav-foreground)! sm:inline">
            WardX
          </Text>
        </div>
        <nav aria-label="Areas" className="flex min-w-0 flex-1 items-stretch overflow-x-auto">
          {sections.map((s) => {
            const active = s.key === section?.key;
            return (
              <button
                key={s.key}
                type="button"
                title={s.label}
                aria-label={s.label}
                aria-current={active ? 'true' : undefined}
                onClick={() => navigate(s.items[0]?.key ?? ROUTES.HOME)}
                className={`flex shrink-0 cursor-pointer items-center gap-2 border-0 border-b-2 bg-transparent px-3 text-[13px] hover:bg-(--nav-hover-bg) hover:text-(--nav-foreground) ${
                  active
                    ? 'border-(--nav-accent) font-semibold text-(--nav-foreground)'
                    : 'border-transparent text-(--nav-item-color)'
                }`}
              >
                {s.icon}
                <span className="hidden md:inline">{s.label}</span>
              </button>
            );
          })}
        </nav>
        <div className="wardx-topbar-tools flex shrink-0 items-center gap-1">
          <NotificationBell />
          <Tooltip title={mode === ThemeMode.DARK ? 'Light theme' : 'Dark theme'}>
            <Button
              type="text"
              size="small"
              aria-label="Toggle theme"
              icon={mode === ThemeMode.DARK ? <SunOutlined /> : <MoonOutlined />}
              onClick={toggle}
            />
          </Tooltip>
          <Dropdown
            trigger={['click']}
            menu={{
              items: [
                { key: UserMenuKey.SECURITY, icon: <LockOutlined />, label: 'Security (MFA)' },
                { key: UserMenuKey.LOGOUT, icon: <LogoutOutlined />, label: 'Sign out everywhere' },
              ],
              onClick: ({ key }) => (key === UserMenuKey.LOGOUT ? void logout() : navigate(ROUTES.SECURITY)),
            }}
          >
            <button
              type="button"
              aria-label="Your account"
              className="flex cursor-pointer items-center gap-1.5 border-0 bg-transparent text-xs text-(--nav-foreground)"
            >
              <Avatar size={24}>{user?.username?.slice(0, 1)?.toUpperCase()}</Avatar>
              <span className="hidden lg:inline">{user?.full_name || user?.username}</span>
            </button>
          </Dropdown>
        </div>
      </header>
      <Layout className="min-w-0" hasSider>
        {panel && wide && !hidden && (
          <aside
            style={{ width: PANEL_WIDTH }}
            className="sticky top-12 h-[calc(100vh-3rem)] shrink-0 overflow-y-auto border-r border-(--border) bg-(--card)"
          >
            {panel}
          </aside>
        )}
        {panel && !wide && (
          <Drawer
            open={sheetOpen}
            onClose={() => setSheetOpen(false)}
            placement="left"
            size={PANEL_WIDTH + 40}
            title={section.label}
            styles={{ body: { padding: 0 } }}
          >
            {panel}
          </Drawer>
        )}
        <Layout.Content className="min-w-0">
          <div className="flex min-h-11 items-center gap-2 px-3 pt-1">
            {panel && (
              <Button
                type="text"
                size="small"
                aria-label={panelShown ? 'Hide panel' : 'Show panel'}
                aria-expanded={panelShown}
                icon={panelShown ? <MenuFoldOutlined /> : <MenuUnfoldOutlined />}
                onClick={() => (wide ? setHidden((h) => !h) : setSheetOpen((o) => !o))}
              />
            )}
            {/* The current page's heading lands here (PageShell portals it in). */}
            <div ref={setHeadingSlot} className="flex min-w-0 flex-1 items-center" />
            {user?.role ? <StatusTag label={user.role} variant={StatusVariant.OUTLINE} /> : null}
          </div>
          <div className="px-2 pb-2">
            <PageHeadingSlotContext.Provider value={headingSlot}>
              <SuspenseBoundary>
                <Outlet />
              </SuspenseBoundary>
            </PageHeadingSlotContext.Provider>
          </div>
        </Layout.Content>
      </Layout>
    </Layout>
  );
}

export default BaseLayout;
