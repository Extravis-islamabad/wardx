import { Input, Modal } from 'antd';
import { useEffect, useState } from 'react';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { useUpdateCompany } from '@/features/companies/hooks';
import type { Company } from '@/services/identity-services';
import { notify } from '@/utils/notify';

export function RenameCompanyModal({ company, onClose }: { company: Company | null; onClose: () => void }) {
  const { mutateAsync: update, isPending } = useUpdateCompany();
  const [name, setName] = useState('');
  useEffect(() => setName(company?.name ?? ''), [company]);

  const save = async () => {
    if (!company) return;
    try {
      await update({ id: company.id, name: name.trim() });
      notify.success('Company renamed');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal
      open={company !== null}
      title={<ModalTitle>Rename company</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="px-2 border-0">
        <FormField label="Company name" htmlFor="company-rename" required>
          <Input id="company-rename" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        </FormField>
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            size="small"
            loading={isPending}
            disabled={name.trim().length < 2}
            onClick={() => void save()}
          >
            Save
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default RenameCompanyModal;
