import {
  AppstoreOutlined,
  ClockCircleOutlined,
  FireOutlined,
  FolderOpenOutlined,
  FolderOutlined,
  StarOutlined,
  UserOutlined,
  UnlockOutlined,
} from '@ant-design/icons';
import { Input, Skeleton, Tree, type TreeDataNode } from 'antd';
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import ErrorState from '@/components/state/ErrorState';
import { ROUTES } from '@/constants/enums/routes';
import { Shelf, SHELF_LABEL, VaultParam } from '@/constants/enums/vault';
import { buildFolderTree, folderTrail, isOwnFolder, type FolderNode } from '@/features/safes/folderTree';
import { PERMISSIONS } from '@/constants/enums/permissions';
import { useAuth } from '@/context/AuthContext';
import { useOpenPersonalFolder } from '@/features/inventory/hooks';
import { useFolders } from '@/features/safes/hooks';
import { PanelLabel, PanelLink } from './PanelLink';

const SHELF_ICON: Record<Shelf, ReactNode> = {
  [Shelf.STARRED]: <StarOutlined />,
  [Shelf.RECENT]: <ClockCircleOutlined />,
  [Shelf.MOST_OPENED]: <FireOutlined />,
  [Shelf.HELD]: <UnlockOutlined />,
};

const toTreeData = (nodes: FolderNode[]): TreeDataNode[] =>
  nodes.map((n) => ({
    key: n.id,
    title: (
      <span className={`flex min-w-0 items-center gap-1.5 ${n.is_active ? '' : 'opacity-50'}`} title={n.name}>
        <span className="truncate">{n.name}</span>
        {n.account_count > 0 && <span className="text-[11px] opacity-60">{n.account_count}</span>}
      </span>
    ),
    icon: ({ expanded }: { expanded?: boolean }) =>
      expanded && n.children.length ? <FolderOpenOutlined /> : <FolderOutlined />,
    children: toTreeData(n.children),
  }));

/** The vault inside the sidebar: personal shelves, then the folder tree. */
export function VaultPanel() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [params] = useSearchParams();
  const folders = useFolders();
  const { canAccess } = useAuth();
  const { mutateAsync: openPersonal, isPending: openingPersonal } = useOpenPersonalFolder();
  const [filter, setFilter] = useState('');
  const [opened, setOpened] = useState<string[]>([]);

  const onList = pathname === ROUTES.ACCOUNTS;
  const shelf = onList ? params.get(VaultParam.SHELF) : null;
  const folderId = onList ? params.get(VaultParam.FOLDER) : null;
  const own = folders.data?.find(isOwnFolder);
  // The own folder has its link above the tree.
  const all = useMemo(() => (folders.data ?? []).filter((f) => f.id !== own?.id), [folders.data, own?.id]);

  // Filtering keeps each match with the folders above it.
  const shown = useMemo(() => {
    const term = filter.trim().toLowerCase();
    if (!term) return all;
    const keep = new Set(
      all.filter((f) => f.name.toLowerCase().includes(term)).flatMap((f) => folderTrail(all, f.id).map((t) => t.id)),
    );
    return all.filter((f) => keep.has(f.id));
  }, [all, filter]);
  const treeData = useMemo(() => toTreeData(buildFolderTree(shown)), [shown]);
  const expanded = filter.trim() ? shown.map((f) => f.id) : opened;

  // Arriving at a folder opens the ones above it; after that they fold as the user likes.
  useEffect(() => {
    const above = folderTrail(all, folderId).slice(0, -1);
    if (above.length) setOpened((now) => [...new Set([...now, ...above.map((f) => f.id)])]);
  }, [all, folderId]);

  const fold = (id: string, isOpen: boolean) =>
    setOpened((now) => (isOpen ? now.filter((k) => k !== id) : [...new Set([...now, id])]));

  const open = (param?: VaultParam, value?: string) =>
    navigate(param && value ? `${ROUTES.ACCOUNTS}?${param}=${encodeURIComponent(value)}` : ROUTES.ACCOUNTS);

  const goPersonal = async () => {
    if (openingPersonal) return;
    try {
      open(VaultParam.FOLDER, own?.id ?? (await openPersonal()).id);
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <>
      <PanelLink
        icon={<AppstoreOutlined />}
        label="Everything"
        active={onList && !shelf && !folderId}
        onClick={() => open()}
      />
      {Object.values(Shelf).map((s) => (
        <PanelLink
          key={s}
          icon={SHELF_ICON[s]}
          label={SHELF_LABEL[s]}
          active={shelf === s}
          onClick={() => open(VaultParam.SHELF, s)}
        />
      ))}
      {canAccess({ permission: PERMISSIONS.ACCESS_USE }) && (
        <PanelLink
          icon={<UserOutlined />}
          label="My passwords"
          active={!!own && folderId === own.id}
          onClick={() => void goPersonal()}
        />
      )}
      <PanelLabel>Folders</PanelLabel>
      <div className="pr-4 pb-1 pl-10">
        <Input
          size="small"
          allowClear
          placeholder="Find a folder"
          aria-label="Find a folder"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        />
      </div>
      {folders.isLoading ? (
        <Skeleton active title={false} className="pr-4 pl-10" />
      ) : folders.isError ? (
        <div className="p-2">
          <ErrorState error={folders.error} title="Couldn't load folders" onRetry={() => void folders.refetch()} />
        </div>
      ) : treeData.length === 0 ? (
        <p className="m-0 py-1 pl-10 text-[13px] text-(--nav-item-color)">{filter ? 'No match' : 'No folders yet'}</p>
      ) : (
        <Tree
          className="wardx-tree pr-3! pl-7!"
          blockNode
          showIcon
          treeData={treeData}
          selectedKeys={folderId ? [folderId] : []}
          expandedKeys={expanded}
          autoExpandParent={false}
          onExpand={(keys) => setOpened(keys.map(String))}
          // The first click opens a folder; clicking it again folds and unfolds it.
          onSelect={(_, { node }) => {
            const id = String(node.key);
            const again = id === folderId;
            fold(id, again && opened.includes(id));
            if (!again) open(VaultParam.FOLDER, id);
          }}
        />
      )}
    </>
  );
}

export default VaultPanel;
