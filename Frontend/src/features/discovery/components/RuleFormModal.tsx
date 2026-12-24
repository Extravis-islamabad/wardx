import { zodResolver } from '@hookform/resolvers/zod';
import { Input, InputNumber, Modal, Segmented, Select, Switch } from 'antd';
import { useEffect } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { PLATFORMS } from '@/constants/enums/inventory';
import { useSaveRule } from '@/features/discovery/hooks';
import {
  ruleFormSchema,
  ruleFormValues,
  rulePayload,
  type RuleFormValues,
} from '@/features/discovery/schemas/discoverySchemas';
import { FolderSelect } from '@/features/safes/components/FolderSelect';
import type { Rule } from '@/services/discovery-services';
import { notify } from '@/utils/notify';
import { canImportInto } from './ImportFindingsModal';

interface RuleFormModalProps {
  open: boolean;
  rule: Rule | null;
  nextPosition: number;
  onClose: () => void;
}

const KINDS = [
  { value: 'account', label: 'Credentials' },
  { value: 'target', label: 'Systems' },
];
const ACTIONS = [
  { value: 'import', label: 'Import' },
  { value: 'ignore', label: 'Ignore' },
];

export function RuleFormModal({ open, rule, nextPosition, onClose }: RuleFormModalProps) {
  const { mutateAsync: save, isPending } = useSaveRule();
  const {
    control,
    handleSubmit,
    reset,
    watch,
    formState: { errors },
  } = useForm<RuleFormValues>({ resolver: zodResolver(ruleFormSchema), defaultValues: ruleFormValues(null) });
  const accounts = watch('kind') === 'account';
  const imports = watch('action') === 'import';

  useEffect(() => {
    if (open) reset(ruleFormValues(rule, nextPosition));
  }, [open, rule, nextPosition, reset]);

  const onSubmit = async (values: RuleFormValues) => {
    try {
      await save({ id: rule?.id ?? null, payload: rulePayload(values) });
      notify.success(rule ? 'Rule saved' : 'Rule added');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal
      open={open}
      width={600}
      title={<ModalTitle>{rule ? `Edit ${rule.name}` : 'New rule'}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="border-0 px-2">
        <div className="grid grid-cols-[1fr_110px] gap-x-3">
          <FormField label="Name" htmlFor="rule-name" required error={errors.name?.message}>
            <Controller
              control={control}
              name="name"
              render={({ field }) => (
                <Input {...field} id="rule-name" placeholder="Service accounts" status={errors.name ? 'error' : undefined} />
              )}
            />
          </FormField>
          <FormField label="Order" htmlFor="rule-position" error={errors.position?.message}>
            <Controller
              control={control}
              name="position"
              render={({ field }) => (
                <InputNumber
                  {...field}
                  id="rule-position"
                  className="!w-full"
                  min={0}
                  max={10000}
                  onChange={(v) => field.onChange(v ?? 0)}
                />
              )}
            />
          </FormField>
        </div>
        <div className="grid grid-cols-2 gap-x-3">
          <FormField label="For new" htmlFor="rule-kind">
            <Controller
              control={control}
              name="kind"
              render={({ field }) => (
                <Segmented id="rule-kind" value={field.value} onChange={field.onChange} options={KINDS} />
              )}
            />
          </FormField>
          <FormField label="Platform" htmlFor="rule-platform">
            <Controller
              control={control}
              name="platform"
              render={({ field }) => (
                <Select
                  id="rule-platform"
                  className="w-full"
                  allowClear
                  placeholder="Any"
                  value={field.value ?? undefined}
                  onChange={(v) => field.onChange(v ?? null)}
                  options={PLATFORMS}
                  showSearch={{ optionFilterProp: 'label' }}
                />
              )}
            />
          </FormField>
        </div>
        <FormField
          label={accounts ? 'User name' : 'Address'}
          htmlFor="rule-pattern"
          required
          error={errors.pattern?.message}
          hint={accounts ? 'Use * for any text, like svc-*' : 'Use * for any text, like 10.1.*'}
        >
          <Controller
            control={control}
            name="pattern"
            render={({ field }) => (
              <Input {...field} id="rule-pattern" status={errors.pattern ? 'error' : undefined} />
            )}
          />
        </FormField>
        {accounts && (
          <FormField label="Only privileged logins" htmlFor="rule-privileged" hint="Administrators and superusers">
            <Controller
              control={control}
              name="privileged_only"
              render={({ field }) => <Switch id="rule-privileged" checked={field.value} onChange={field.onChange} />}
            />
          </FormField>
        )}
        <FormField label="Do this" htmlFor="rule-action">
          <Controller
            control={control}
            name="action"
            render={({ field }) => (
              <Segmented id="rule-action" value={field.value} onChange={field.onChange} options={ACTIONS} />
            )}
          />
        </FormField>
        {accounts && imports && (
          <FormField label="Into folder" htmlFor="rule-folder" required error={errors.safe_id?.message}>
            <Controller
              control={control}
              name="safe_id"
              render={({ field }) => (
                <FolderSelect
                  id="rule-folder"
                  value={field.value}
                  onChange={field.onChange}
                  allowed={canImportInto}
                  status={errors.safe_id ? 'error' : undefined}
                />
              )}
            />
          </FormField>
        )}
        <FormField label="On" htmlFor="rule-enabled">
          <Controller
            control={control}
            name="enabled"
            render={({ field }) => <Switch id="rule-enabled" checked={field.value} onChange={field.onChange} />}
          />
        </FormField>
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" loading={isPending} onClick={handleSubmit(onSubmit)}>
            {rule ? 'Save rule' : 'Add rule'}
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default RuleFormModal;
