import { Alert, Modal, Switch } from 'antd';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { useFolders, useMoveFolder } from '@/features/safes/hooks';
import { branchIds } from '@/features/safes/folderTree';
import type { Folder } from '@/services/safes-services';
import { notify } from '@/utils/notify';
import { FolderSelect } from './FolderSelect';

type MovableFolder = Pick<Folder, 'id' | 'name' | 'parent_id' | 'inherit_permissions' | 'inherit_policy'>;

/** Moves a folder, or changes what it takes from the folder above: members, policies. */
export function MoveFolderModal({ folder, onClose }: { folder: MovableFolder | null; onClose: () => void }) {
  const folders = useFolders();
  const { mutateAsync: move, isPending } = useMoveFolder();
  const [parentId, setParentId] = useState<string | null>(null);
  const [inherit, setInherit] = useState(false);
  const [inheritPolicy, setInheritPolicy] = useState(false);

  useEffect(() => {
    if (folder) {
      setParentId(folder.parent_id);
      setInherit(folder.inherit_permissions);
      setInheritPolicy(folder.inherit_policy);
    }
  }, [folder]);

  const inside = useMemo(
    () => (folder ? branchIds(folders.data ?? [], folder.id) : new Set<string>()),
    [folder, folders.data],
  );
  const allowed = useCallback((f: Folder) => !inside.has(f.id), [inside]);
  const inheriting = !!parentId && inherit;
  const inheritingPolicy = !!parentId && inheritPolicy;

  const save = async () => {
    if (!folder) return;
    try {
      await move({
        id: folder.id,
        payload: { parent_id: parentId, inherit_permissions: inheriting, inherit_policy: inheritingPolicy },
      });
      notify.success('Folder updated');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure (self_grant_forbidden included).
    }
  };

  return (
    <Modal
      open={folder !== null}
      title={<ModalTitle>{`Move ${folder?.name ?? ''}`}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="px-2 border-0">
        <FormField label="Inside" htmlFor="move-parent" hint="Leave empty for the top level">
          <FolderSelect
            id="move-parent"
            value={parentId}
            onChange={setParentId}
            allowed={allowed}
            placeholder="Top level"
            allowClear
          />
        </FormField>
        <FormField label="Share members with the folder above" htmlFor="move-inherit">
          <Switch id="move-inherit" checked={inheriting} disabled={!parentId} onChange={setInherit} />
        </FormField>
        <FormField
          label="Use the policies of the folder above"
          htmlFor="move-inherit-policy"
          hint="Approval, rotation and application access."
        >
          <Switch
            id="move-inherit-policy"
            checked={inheritingPolicy}
            disabled={!parentId}
            onChange={setInheritPolicy}
          />
        </FormField>
        {inheritingPolicy && !folder?.inherit_policy && (
          <Alert
            className="mb-3!"
            type="warning"
            showIcon
            title="This folder's own policies will be replaced, and so will those of the folders below that follow it."
          />
        )}
        {inheriting && !folder?.inherit_permissions && (
          <Alert
            className="mb-3!"
            type="warning"
            showIcon
            title="This folder's own members will be removed. People get access from the folder above instead."
          />
        )}
        {!inheriting && folder?.inherit_permissions && (
          <Alert
            className="mb-3!"
            type="info"
            showIcon
            title="The folder starts with a copy of its current members, so nobody loses access."
          />
        )}
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" loading={isPending} onClick={() => void save()}>
            Save
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default MoveFolderModal;
