import { Input, Modal, Switch } from 'antd';
import { useState } from 'react';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { useChangeSites } from '@/features/inventory/hooks';
import type { Site } from '@/services/inventory-services';
import { notify } from '@/utils/notify';

export function SiteFormModal({ site, onClose }: { site: Site | null; onClose: () => void }) {
  const { save } = useChangeSites();
  const [name, setName] = useState(site?.name ?? '');
  const [description, setDescription] = useState(site?.description ?? '');
  const [active, setActive] = useState(site?.is_active ?? true);

  const submit = async () => {
    try {
      await save.mutateAsync({
        id: site?.id ?? null,
        payload: { name: name.trim(), description: description.trim() || null, is_active: active },
      });
      notify.success(site ? 'Remote network saved' : 'Remote network added');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal open title={<ModalTitle>{site ? `Edit ${site.name}` : 'New remote network'}</ModalTitle>} onCancel={onClose} footer={null}>
      <Box className="border-0 px-2">
        <FormField label="Name" htmlFor="site-name" required>
          <Input
            id="site-name"
            maxLength={120}
            placeholder="Lahore branch"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </FormField>
        <FormField label="Description" htmlFor="site-description">
          <Input.TextArea
            id="site-description"
            rows={2}
            maxLength={1000}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </FormField>
        {site && (
          <FormField label="In use" htmlFor="site-active" hint="Off: its engines are turned away and nothing there is reached.">
            <Switch id="site-active" checked={active} onChange={setActive} />
          </FormField>
        )}
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" disabled={!name.trim()} loading={save.isPending} onClick={() => void submit()}>
            Save
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default SiteFormModal;
