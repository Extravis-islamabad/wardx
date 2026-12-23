import { MenuOutlined } from '@ant-design/icons';
import { Button, Drawer, Grid } from 'antd';
import { useEffect, useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import SuspenseBoundary from '@/components/SuspenseBoundary';
import { LocationTrail } from './LocationTrail';
import { Logo } from './Logo';
import { PageHeadingSlotContext } from './PageHeadingSlot';
import { Sidebar } from './Sidebar';

const PANEL_STORAGE_KEY = 'wardx.panel.hidden';
const SIDEBAR_WIDTH = 256;

const readHidden = (): boolean => {
  try {
    return localStorage.getItem(PANEL_STORAGE_KEY) === '1';
  } catch {
    return false;
  }
};

/** The console frame: one sidebar on the left, the page (heading, actions, content) beside it. */
export function BaseLayout() {
  const { pathname, search } = useLocation();
  const wide = Grid.useBreakpoint().lg ?? true;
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

  // On a narrow screen the sidebar is a sheet: choosing something closes it.
  useEffect(() => setSheetOpen(false), [pathname, search]);

  return (
    <div className="flex min-h-screen">
      {wide && !hidden && (
        <aside style={{ width: SIDEBAR_WIDTH }} className="wx-sidebar-scroll sticky top-0 h-screen shrink-0 overflow-y-auto">
          <Sidebar onHide={() => setHidden(true)} />
        </aside>
      )}
      {!wide && (
        <Drawer
          open={sheetOpen}
          onClose={() => setSheetOpen(false)}
          placement="left"
          size={SIDEBAR_WIDTH + 24}
          closable={false}
          styles={{ body: { padding: 0 } }}
          aria-label="Menu"
        >
          <Sidebar />
        </Drawer>
      )}
      <div className="min-w-0 flex-1">
        {!wide && (
          <header className="wx-nav-tools sticky top-0 z-20 flex h-14 items-center gap-3 bg-(--nav-background) px-3">
            <Button type="text" aria-label="Show menu" icon={<MenuOutlined />} onClick={() => setSheetOpen(true)} />
            <Logo onNav className="h-9 w-auto" />
          </header>
        )}
        <main className="mx-auto max-w-[1680px] px-4 pt-5 pb-8 md:px-8 md:pt-7">
          <div className="flex items-start gap-3">
            {wide && hidden && (
              <Button aria-label="Show menu" icon={<MenuOutlined />} onClick={() => setHidden(false)} />
            )}
            <div className="min-w-0 flex-1">
              <LocationTrail />
            </div>
          </div>
          {/* The current page's heading and actions land here (PageShell portals them in). */}
          <div ref={setHeadingSlot} className="mb-5 min-w-0" />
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
