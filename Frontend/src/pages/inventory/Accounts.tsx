import { FolderAddOutlined, PlusOutlined, SettingOutlined } from '@ant-design/icons';
import { Checkbox, Input } from 'antd';
import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Button, PageShell } from '@/components';
import { PERMISSIONS } from '@/constants/enums/permissions';
import { SEARCH_PARAM } from '@/constants/enums/routes';
import { Shelf, SHELF_LABEL, VaultParam } from '@/constants/enums/vault';
import { useAuth } from '@/context/AuthContext';
import { AccountsTable } from '@/features/inventory/components';
import AccountKpis from '@/features/inventory/components/accounts/AccountKpis';
import { useAccounts } from '@/features/inventory/hooks';
import { SafeFormModal, SafeMembersDrawer } from '@/features/safes/components';
import { folderLabel, isOwnFolder } from '@/features/safes/folderTree';
import { useFolders, useSafe } from '@/features/safes/hooks';
import { usePagination } from '@/hooks';
import { useAccountDialogs } from './useAccountDialogs';

const EMPTY: Record<Shelf, string> = {
  [Shelf.STARRED]: 'Nothing starred yet. Use the star beside a credential to keep it here.',
  [Shelf.RECENT]: 'Credentials you open appear here.',
  [Shelf.MOST_OPENED]: 'Credentials you open often appear here.',
  [Shelf.HELD]: 'You hold nothing right now.',
};

const shelfOf = (value: string | null): Shelf | undefined => Object.values(Shelf).find((s) => s === value);

/** The vault: every account you may list, one of your shelves, or one folder. */
export default function Accounts() {
  const { canAccess } = useAuth();
  const canManageFolders = canAccess({ permission: PERMISSIONS.SAFES_MANAGE });
  const [params] = useSearchParams();
  const shelf = shelfOf(params.get(VaultParam.SHELF));
  const folderId = params.get(VaultParam.FOLDER);
  const folders = useFolders();
  const folder = folders.data?.find((f) => f.id === folderId);
  const asked = params.get(SEARCH_PARAM) ?? '';
  const [search, setSearch] = useState(asked);
  const [deep, setDeep] = useState(false);
  const [addingFolder, setAddingFolder] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const openFolder = useSafe(settingsOpen ? folderId : null);
  const { page, page_size, setPage, paginationFor } = usePagination();

  // Another folder or shelf starts from its first page.
  useEffect(() => setPage(1), [shelf, folderId, asked, setPage]);
  // What was typed in the search box of the top bar.
  useEffect(() => setSearch(asked), [asked]);

  const accounts = useAccounts({
    page,
    page_size,
    search: search || undefined,
    shelf,
    safe_id: folderId ?? undefined,
    include_subfolders: folderId && deep ? true : undefined,
  });
  const { actions, addAccount, addPersonal, breakGlassAny, canManage, canBreakGlass, dialogs } = useAccountDialogs({
    accounts: accounts.data?.data,
    folderId,
  });
  const folderPermissions = useMemo(
    () => Object.fromEntries(folders.data?.map((f) => [f.id, f.my_permissions]) ?? []),
    [folders.data],
  );

  const own = !!folder && isOwnFolder(folder);
  const hasSubfolders = !!folderId && !!folders.data?.some((f) => f.parent_id === folderId);
  const emptyText = search
    ? 'No credential matches your search.'
    : shelf
      ? EMPTY[shelf]
      : hasSubfolders && !deep
        ? 'No credentials directly in this folder. Tick "Include subfolders" to see the ones below it.'
        : own
          ? 'Nothing here yet. Passwords you add are only for you.'
          : 'No credentials here yet.';

  return (
    <PageShell
      title={(folder && folderLabel(folder)) ?? (shelf ? SHELF_LABEL[shelf] : 'All credentials')}
      kpis={!shelf && !folderId ? <AccountKpis /> : undefined}
      actions={
        <>
          {folderId && !own && (
            <Checkbox
              checked={deep}
              onChange={(e) => {
                setDeep(e.target.checked);
                setPage(1);
              }}
            >
              Include subfolders
            </Checkbox>
          )}
          <Input.Search
            key={asked}
            defaultValue={asked}
            allowClear
            placeholder="User, asset or address"
            onSearch={(v) => {
              setSearch(v);
              setPage(1);
            }}
          />
          {canBreakGlass && (
            <Button variant="danger" onClick={breakGlassAny}>
              Emergency access
            </Button>
          )}
          {folder && !own && (
            <Button variant="admin" icon={<SettingOutlined />} onClick={() => setSettingsOpen(true)}>
              Members and policy
            </Button>
          )}
          {canManageFolders && !folder?.personal && (
            <Button variant="admin" icon={<FolderAddOutlined />} onClick={() => setAddingFolder(true)}>
              New folder
            </Button>
          )}
          {own && (
            <Button variant="primary" icon={<PlusOutlined />} onClick={addPersonal}>
              Add password
            </Button>
          )}
          {canManage && !folder?.personal && (
            <Button variant="primary" icon={<PlusOutlined />} onClick={addAccount}>
              Add credential
            </Button>
          )}
        </>
      }
    >
      <AccountsTable
        query={accounts}
        pagination={paginationFor(accounts.data?.total)}
        actions={actions}
        folderPermissions={folderPermissions}
        emptyText={emptyText}
      />
      {dialogs}
      {canManageFolders && (
        <SafeFormModal open={addingFolder} parentId={folderId} onClose={() => setAddingFolder(false)} />
      )}
      <SafeMembersDrawer safe={openFolder.data ?? null} onClose={() => setSettingsOpen(false)} />
    </PageShell>
  );
}
