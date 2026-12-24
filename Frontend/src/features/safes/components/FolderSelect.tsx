import { TreeSelect } from 'antd';
import { useMemo } from 'react';
import { useFolders } from '@/features/safes/hooks';
import { buildFolderTree, folderOptions } from '@/features/safes/folderTree';
import type { Folder } from '@/services/safes-services';

interface FolderSelectProps {
  id: string;
  value: string | null | undefined;
  onChange: (_id: string | null) => void;
  /** Folders that may be picked; the others show greyed out. */
  allowed?: (_folder: Folder) => boolean;
  placeholder?: string;
  allowClear?: boolean;
  status?: 'error';
}

/** Picks a folder from the tree. */
export function FolderSelect({ id, value, onChange, allowed, placeholder, allowClear, status }: FolderSelectProps) {
  const folders = useFolders();
  const treeData = useMemo(
    () => folderOptions(buildFolderTree((folders.data ?? []).filter((f) => !f.personal)), allowed),
    [folders.data, allowed],
  );
  return (
    <TreeSelect
      id={id}
      className="w-full"
      value={value ?? undefined}
      onChange={(v: string | undefined) => onChange(v ?? null)}
      treeData={treeData}
      loading={folders.isLoading}
      placeholder={placeholder}
      allowClear={allowClear}
      showSearch
      treeNodeFilterProp="title"
      treeDefaultExpandAll
      treeLine
      status={status}
    />
  );
}

export default FolderSelect;
