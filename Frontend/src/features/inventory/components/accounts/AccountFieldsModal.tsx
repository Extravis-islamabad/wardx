import { Checkbox, Modal, Select } from 'antd';
import { useEffect, useMemo, useState } from 'react';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { useSetAccountFields } from '@/features/inventory/hooks';
import { useTemplates } from '@/features/templates/hooks';
import type { Account } from '@/services/inventory-services';
import { notify } from '@/utils/notify';
import { missingFields, TemplateFieldInputs, type FieldValues } from './TemplateFieldInputs';

/** An account's template and the values of its fields. */
export function AccountFieldsModal({ account, onClose }: { account: Account | null; onClose: () => void }) {
  const templates = useTemplates({ enabled: account !== null });
  const { mutateAsync: save, isPending } = useSetAccountFields();
  const [templateId, setTemplateId] = useState<string | null>(null);
  const [values, setValues] = useState<FieldValues>({});
  const [clearing, setClearing] = useState<string[]>([]);

  useEffect(() => {
    if (!account) return;
    setTemplateId(account.template?.id ?? null);
    setValues(Object.fromEntries(account.fields.filter((f) => !f.secret).map((f) => [f.key, f.value ?? ''])));
    setClearing([]);
  }, [account]);

  const choices = useMemo(
    () => (templates.data ?? []).filter((t) => t.secret_type === account?.secret_type),
    [templates.data, account],
  );
  const template = choices.find((t) => t.id === templateId);
  const same = templateId === (account?.template?.id ?? null);
  const stored = same ? (account?.fields ?? []).filter((f) => f.secret && f.filled) : [];
  const kept = stored.map((f) => f.key).filter((k) => !clearing.includes(k));

  const submit = async () => {
    if (!account) return;
    const fields = template?.fields ?? [];
    const missing = missingFields(fields, values, kept);
    if (missing.length > 0) {
      notify.error(`Fill in: ${missing.join(', ')}`);
      return;
    }
    // A blank secret field is left out (it keeps its value) unless the user asked to clear it.
    const sent = fields
      .filter((f) => !f.secret || values[f.key] || clearing.includes(f.key))
      .map((f) => [f.key, values[f.key] ?? '']);
    try {
      await save({ id: account.id, template_id: templateId, fields: Object.fromEntries(sent) });
      notify.success('Details saved');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal
      open={account !== null}
      title={<ModalTitle>{`Details of ${account?.username}@${account?.target?.name}`}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="border-0 px-2">
        <FormField
          label="Template"
          htmlFor="fields-template"
          hint={same || !account?.template ? undefined : 'Values the new template has no field for are removed.'}
        >
          <Select
            id="fields-template"
            className="w-full"
            allowClear
            placeholder="None"
            loading={templates.isLoading}
            value={templateId ?? undefined}
            onChange={(v?: string) => setTemplateId(v ?? null)}
            options={choices.map((t) => ({ value: t.id, label: t.name }))}
          />
        </FormField>
        {template && (
          <TemplateFieldInputs fields={template.fields} value={values} onChange={setValues} filled={kept} />
        )}
        {stored.map((f) => (
          <div key={f.key} className="mb-1">
            <Checkbox
              checked={clearing.includes(f.key)}
              onChange={(e) => setClearing((c) => (e.target.checked ? [...c, f.key] : c.filter((k) => k !== f.key)))}
            >
              Clear the stored {f.label}
            </Checkbox>
          </div>
        ))}
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            size="small"
            loading={isPending}
            disabled={!!templateId && !template}
            onClick={() => void submit()}
          >
            Save
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default AccountFieldsModal;
