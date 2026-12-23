import {
  DownOutlined,
  LockOutlined,
  LogoutOutlined,
  MenuFoldOutlined,
  MoonOutlined,
  SunOutlined,
} from '@ant-design/icons';
import { Button, Dropdown, Tooltip } from 'antd';
import { useEffect, useMemo, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ROUTES } from '@/constants/enums/routes';
import { ThemeMode } from '@/constants/enums/theme';
import { getAccessibleSections, locate, VAULT_SECTION } from '@/constants/menuConfig';
import { useAuth } from '@/context/AuthContext';
import { NotificationBell } from '@/features/notify/components';
import { useTheme } from '@/theme';
import { Logo } from './Logo';
import { PanelLink } from './PanelLink';
import { VaultPanel } from './VaultPanel';

enum UserMenuKey {
  SECURITY = 'security',
  LOGOUT = 'logout',
}

const initials = (name: string): string =>
  name
    .split(/[\s._-]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w.charAt(0).toUpperCase())
    .join('');

/**
 * Logo, who is signed in, then the areas. Clicking an area with several pages opens it, and
 * clicking it again folds it; one area is open at a time.
 */
export function Sidebar({ onHide }: { onHide?: () => void }) {
  const { user, logout, canAccess } = useAuth();
  const { mode, toggle } = useTheme();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const sections = useMemo(() => getAccessibleSections(canAccess), [canAccess]);
  const { section, item } = locate(sections, pathname);
  const name = user?.full_name || user?.username || '';

  const here = section?.key ?? null;
  const [openKey, setOpenKey] = useState<string | null>(here);
  // An area's content is built the first time it opens, then kept so it folds smoothly.
  const [built, setBuilt] = useState<string[]>(here ? [here] : []);
  const show = (key: string | null) => {
    setOpenKey(key);
    if (key) setBuilt((now) => (now.includes(key) ? now : [...now, key]));
  };
  // Arriving in another area (a link, the trail) opens it.
  useEffect(() => show(here), [here]);

  return (
    <div className="wx-sidebar flex min-h-full flex-col bg-(--nav-background) pb-4">
      <div className="px-6 pt-5 pb-4">
        <Logo onNav className="h-14 w-auto" />
      </div>
      <div className="mx-6 flex flex-col items-center gap-1 border-y border-(--nav-divider) py-4">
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
            aria-label={`Your account: ${name}`}
            className="flex max-w-full cursor-pointer flex-col items-center gap-1 border-0 bg-transparent p-0"
          >
            <span className="mb-1 flex h-14 w-14 items-center justify-center rounded-full bg-(--nav-avatar-bg) text-base font-bold text-(--nav-avatar-text)">
              {initials(name)}
            </span>
            <span className="max-w-full truncate text-[15px] font-semibold text-(--nav-foreground)">{name}</span>
            <span className="text-[13px] text-(--nav-item-color) capitalize">{user?.custom_role_name ?? user?.role}</span>
            {user?.company_code !== 'default' && user?.company_name && (
              <span className="max-w-full truncate text-xs text-(--nav-item-color)">{user.company_name}</span>
            )}
          </button>
        </Dropdown>
        <div className="wx-nav-tools mt-1 flex items-center gap-1">
          <NotificationBell />
          <Tooltip title={mode === ThemeMode.DARK ? 'Light theme' : 'Dark theme'}>
            <Button
              type="text"
              aria-label="Toggle theme"
              icon={mode === ThemeMode.DARK ? <SunOutlined /> : <MoonOutlined />}
              onClick={toggle}
            />
          </Tooltip>
          {onHide && (
            <Tooltip title="Hide menu">
              <Button type="text" aria-label="Hide menu" icon={<MenuFoldOutlined />} onClick={onHide} />
            </Tooltip>
          )}
        </div>
      </div>
      <nav aria-label="Main" className="flex flex-col gap-1 pt-4">
        {sections.map((s) => {
          const active = s.key === section?.key;
          const isVault = s.key === VAULT_SECTION;
          const folds = isVault || s.items.length > 1;
          const open = folds && s.key === openKey;
          return (
            <div key={s.key} className="flex flex-col">
              <button
                type="button"
                aria-current={active ? 'true' : undefined}
                aria-expanded={folds ? open : undefined}
                onClick={() => (folds ? show(open ? null : s.key) : navigate(s.items[0]?.key ?? ROUTES.HOME))}
                className={`mx-4 flex h-11 cursor-pointer items-center gap-3 border-0 border-l-3 px-3 text-left text-[15px] transition-colors hover:bg-(--nav-hover-bg) hover:text-(--nav-foreground) ${
                  active
                    ? 'border-(--nav-accent) bg-(--nav-selected-bg) font-semibold text-(--nav-foreground)'
                    : 'border-transparent bg-transparent text-(--nav-item-color)'
                }`}
              >
                <span className="text-lg leading-none">{s.icon}</span>
                <span className="flex-1">{s.label}</span>
                {folds && (
                  <DownOutlined className={`text-[11px] transition-transform duration-200 ${open ? 'rotate-180' : ''}`} />
                )}
              </button>
              {folds && (
                <div className="wx-fold" data-open={open}>
                  <div className="flex flex-col">
                    {built.includes(s.key) && (
                      <div className="flex flex-col pt-1.5 pb-2">
                        {isVault ? (
                          <VaultPanel />
                        ) : (
                          s.items.map((i) => (
                            <PanelLink
                              key={i.key}
                              icon={i.icon}
                              label={i.label}
                              active={i.key === item?.key}
                              onClick={() => navigate(i.key)}
                            />
                          ))
                        )}
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </nav>
    </div>
  );
}

export default Sidebar;
