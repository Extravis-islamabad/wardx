import { SafePermission } from '@/constants/enums/safes';
import type { Folder } from '@/services/safes-services';

export interface FolderNode extends Folder {
  children: FolderNode[];
}

/** The flat list from the API as a tree; siblings keep the API's name order. */
export function buildFolderTree(folders: Folder[]): FolderNode[] {
  const nodes = new Map(folders.map((f) => [f.id, { ...f, children: [] as FolderNode[] }]));
  const roots: FolderNode[] = [];
  for (const node of nodes.values()) {
    const parent = node.parent_id ? nodes.get(node.parent_id) : undefined;
    (parent ? parent.children : roots).push(node);
  }
  return roots;
}

/** The signed-in user's own folder; the holder of everyone's is personal too, but grants nothing. */
export const isOwnFolder = (f: Folder): boolean =>
  f.personal && f.my_permissions.includes(SafePermission.MANAGE_ACCOUNTS);

export const folderLabel = (f: Folder): string => (isOwnFolder(f) ? 'My passwords' : f.name);

/** The folder and its ancestors, outermost first. */
export function folderTrail(folders: Folder[] | undefined, id: string | null | undefined): Folder[] {
  const byId = new Map(folders?.map((f) => [f.id, f]));
  const trail: Folder[] = [];
  let at = id ? byId.get(id) : undefined;
  while (at && !trail.includes(at)) {
    trail.unshift(at);
    at = at.parent_id ? byId.get(at.parent_id) : undefined;
  }
  return trail;
}

/** The folder and everything inside it. */
export function branchIds(folders: Folder[], id: string): Set<string> {
  const ids = new Set([id]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const f of folders) {
      if (f.parent_id && ids.has(f.parent_id) && !ids.has(f.id)) {
        ids.add(f.id);
        grew = true;
      }
    }
  }
  return ids;
}

interface FolderOption {
  value: string;
  title: string;
  disabled: boolean;
  children: FolderOption[];
}

/** Options for an antd TreeSelect; folders that fail `allowed` show but cannot be picked. */
export const folderOptions = (nodes: FolderNode[], allowed: (_f: Folder) => boolean = () => true): FolderOption[] =>
  nodes.map((n) => ({
    value: n.id,
    title: n.name,
    disabled: !allowed(n),
    children: folderOptions(n.children, allowed),
  }));
