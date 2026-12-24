import { Modal } from 'antd';
import { useState } from 'react';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { SafePermission } from '@/constants/enums/safes';
import { useImportFindings } from '@/features/discovery/hooks';
import { FolderSelect } from '@/features/safes/components/FolderSelect';
import type { Finding } from '@/services/discovery-services';
import type { Folder } from '@/services/safes-services';
import { notify } from '@/utils/notify';

interface ImportFindingsModalProps {
  open: boolean;
  findings: Finding[];
  onClose: () => void;
  onDone: () => void;
}

export const canImportInto = (f: Folder) => f.my_permissions.includes(SafePermission.MANAGE_ACCOUNTS);

const count = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`;

export function ImportFindingsModal({ open, findings, onClose, onDone }: ImportFindingsModalProps) {
  const [folder, setFolder] = useState<string | null>(null);
  const { mutateAsync: bringIn, isPending } = useImportFindings();
  const accounts = findings.filter((f) => f.kind === 'account').length;
  const systems = findings.length - accounts;

  const onImport = async () => {
    try {
      const { imported, problems } = (await bringIn({ ids: findings.map((f) => f.id), safeId: folder })).data;
      if (imported) notify.success(`${imported} imported`);
      if (problems.length)
        notify.warning({
          title: `${problems.length} not imported`,
          description: problems.slice(0, 5).join('\n'),
          className: 'whitespace-pre-line',
          duration: 12,
        });
      onDone();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  const what = [systems && count(systems, 'system'), accounts && count(accounts, 'account')].filter(Boolean);
  return (
    <Modal
      open={open}
      title={<ModalTitle>{`Import ${what.join(' and ')}`}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="border-0 px-2">
        {systems > 0 && (
          <p className="mb-3">Systems become assets. Check the platform of each and accept its key before use.</p>
        )}
        {accounts > 0 && (
          <>
            <p className="mb-3">
              Credentials come in without a password. Store it, or use Reconcile on the credential to have PAMX set a new one.
            </p>
            <FormField label="Folder for the credentials" htmlFor="import-folder" required>
              <FolderSelect id="import-folder" value={folder} onChange={setFolder} allowed={canImportInto} />
            </FormField>
          </>
        )}
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            size="small"
            loading={isPending}
            disabled={accounts > 0 && !folder}
            onClick={onImport}
          >
            Import
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default ImportFindingsModal;
