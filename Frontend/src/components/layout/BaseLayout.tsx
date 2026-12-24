import { Drawer, Grid } from 'antd';
import { useEffect, useMemo, useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import SuspenseBoundary from '@/components/SuspenseBoundary';
import { getAccessibleSections, locate, VAULT_SECTION } from '@/constants/menuConfig';
import { useAuth } from '@/context/AuthContext';
import { NavRail } from './NavRail';
import { NavSheet } from './NavSheet';
import { PageHeadingSlotContext } from './PageHeadingSlot';
import { TopBar } from './TopBar';
import { VaultPanel } from './VaultPanel';

const PANEL_STORAGE_KEY = 'wardx.panel.hidden';
const RAIL_WIDTH = 92;
const PANEL_WIDTH = 236;
const SHEET_WIDTH = 288;

const readHidden = (): boolean => {
  try {
    return localStorage.getItem(PANEL_STORAGE_KEY) === '1';
  } catch {
    return false;
  }
};

/** The console frame: a slim menu, the vault's folders beside it, and the page under the top bar. */
export function BaseLayout() {
  const { pathname, search } = useLocation();
  const { canAccess } = useAuth();
  const wide = Grid.useBreakpoint().lg ?? true;
  const [hidden, setHidden] = useState(readHidden);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [headingSlot, setHeadingSlot] = useState<HTMLDivElement | null>(null);
  const sections = useMemo(() => getAccessibleSections(canAccess), [canAccess]);
  const inVault = locate(sections, pathname).section?.key === VAULT_SECTION;

  useEffect(() => {
    try {
      localStorage.setItem(PANEL_STORAGE_KEY, hidden ? '1' : '0');
    } catch {
      // Not persisted; fine.
    }
  }, [hidden]);

  // On a narrow screen the menu is a sheet: choosing something closes it.
  useEffect(() => setSheetOpen(false), [pathname, search]);

  return (
    <div className="flex min-h-screen">
      {wide && (
        <aside
          style={{ width: RAIL_WIDTH }}
          className="wx-nav sticky top-0 h-screen shrink-0 overflow-y-auto border-0 border-r border-solid border-(--nav-divider)"
        >
          <NavRail />
        </aside>
      )}
      {wide && inVault && !hidden && (
        <aside
          style={{ width: PANEL_WIDTH }}
          aria-label="Folders"
          className="wx-nav sticky top-0 flex h-screen shrink-0 flex-col overflow-y-auto border-0 border-r border-solid border-(--nav-divider) pt-4 pb-6"
        >
          <VaultPanel />
        </aside>
      )}
      {!wide && (
        <Drawer
          open={sheetOpen}
          onClose={() => setSheetOpen(false)}
          placement="left"
          size={SHEET_WIDTH}
          closable={false}
          styles={{ body: { padding: 0 } }}
          aria-label="Menu"
        >
          <NavSheet />
        </Drawer>
      )}
      <div className="min-w-0 flex-1">
        <TopBar
          wide={wide}
          onMenu={() => setSheetOpen(true)}
          panelShown={inVault ? !hidden : null}
          onPanel={() => setHidden((now) => !now)}
        />
        <main className="mx-auto max-w-[1720px] px-4 pt-5 pb-8 lg:px-6">
          {/* The current page's heading and actions land here (PageShell portals them in). */}
          <div ref={setHeadingSlot} className="mb-5 min-w-0 empty:hidden" />
          <PageHeadingSlotContext.Provider value={headingSlot}>
            <SuspenseBoundary>
              <Outlet />
            </SuspenseBoundary>
          </PageHeadingSlotContext.Provider>
        </main>
      </div>
    </div>
  );
}

export default BaseLayout;
