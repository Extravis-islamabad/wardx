import { zodResolver } from '@hookform/resolvers/zod';
import { Input, InputNumber, Modal, Select, Switch } from 'antd';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Controller, useForm, useWatch } from 'react-hook-form';
import { Box, Button, FormField, ModalFooter, ModalTitle, SecretInput } from '@/components';
import { isSnmpType, SECRET_TYPES } from '@/constants/enums/inventory';
import { SafePermission } from '@/constants/enums/safes';
import { PICKER_PAGE } from '@/constants/globals';
import { useCreateAccount, useTargets, useUpdateAccount } from '@/features/inventory/hooks';
import { FolderSelect } from '@/features/safes/components/FolderSelect';
import { useFolders } from '@/features/safes/hooks';
import { useTemplates } from '@/features/templates/hooks';
import type { Folder } from '@/services/safes-services';
import {
  accountFormSchema,
  accountFormValuesFrom,
  type AccountFormValues,
} from '@/features/inventory/schemas/accountSchema';
import type { Account, SnmpSecret } from '@/services/inventory-services';
import { missingFields, TemplateFieldInputs, type FieldValues } from './TemplateFieldInputs';
import { emptySnmpSecret, SnmpSecretFields, snmpPayload } from './SnmpSecretFields';
import { notify } from '@/utils/notify';

interface AccountFormModalProps {
  open: boolean;
  /** When set, the modal edits this account's policy; otherwise it adds one. */
  account?: Account | null;
  /** A new account starts in this folder, if the user may add to it. */
  folderId?: string | null;
  onClose: () => void;
}

export function AccountFormModal({ open, account, folderId, onClose }: AccountFormModalProps) {
  const editing = !!account;
  const targets = useTargets(PICKER_PAGE, { enabled: open });
  const folders = useFolders();
  // Only folders the user may manage accounts in (both ends of a move need it), and where it is now.
  const currentId = account?.safe?.id;
  const allowed = useCallback(
    (f: Folder) =>
      f.id === currentId || (f.is_active && f.my_permissions.includes(SafePermission.MANAGE_ACCOUNTS)),
    [currentId],
  );
  const startIn = useMemo(
    () => folders.data?.find((f) => f.id === folderId && allowed(f))?.id,
    [folders.data, folderId, allowed],
  );
  const { mutateAsync: createAccount, isPending: creating } = useCreateAccount();
  const { mutateAsync: updateAccount, isPending: updating } = useUpdateAccount();
  const {
    control,
    handleSubmit,
    reset,
    setValue,
    formState: { errors },
  } = useForm<AccountFormValues>({
    resolver: zodResolver(accountFormSchema),
    defaultValues: accountFormValuesFrom(account, startIn),
  });

  const secretType = useWatch({ control, name: 'secret_type' });
  const templateId = useWatch({ control, name: 'template_id' });
  const templates = useTemplates({ enabled: open && !editing });
  const template = templates.data?.find((t) => t.id === templateId);
  const [fieldValues, setFieldValues] = useState<FieldValues>({});
  const snmp = !editing && isSnmpType(secretType);
  const [snmpSecret, setSnmpSecret] = useState<SnmpSecret>(emptySnmpSecret('snmp_v2c'));

  useEffect(() => {
    if (!open) return;
    reset(accountFormValuesFrom(account, startIn));
    setFieldValues({});
  }, [open, account, startIn, reset]);

  useEffect(() => {
    if (isSnmpType(secretType)) setSnmpSecret(emptySnmpSecret(secretType));
  }, [secretType]);

  const onSubmit = async (values: AccountFormValues) => {
    const missing = missingFields(template?.fields ?? [], fieldValues);
    if (missing.length > 0) {
      notify.error(`Fill in: ${missing.join(', ')}`);
      return;
    }
    try {
      if (account) {
        // Target, username and secret type are fixed once the account exists.
        const { safe_id, description, exclusive_checkout, max_checkout_minutes } = values;
        await updateAccount({
          id: account.id,
          payload: { safe_id, description, exclusive_checkout, max_checkout_minutes },
        });
      } else {
        const fields = Object.fromEntries((template?.fields ?? []).map((f) => [f.key, fieldValues[f.key] ?? '']));
        await createAccount({
          ...values,
          template_id: template?.id,
          fields,
          ...(snmp ? { secret: undefined, snmp: snmpPayload(snmpSecret) } : { secret: values.secret || undefined }),
        });
      }
      notify.success(editing ? 'Credential updated' : 'Credential added');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal
      open={open}
      title={
        <ModalTitle>{account ? `Edit ${account.username}@${account.target?.name}` : 'Add privileged credential'}</ModalTitle>
      }
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="px-2 border-0">
        {!editing && (
          <FormField label="Template" htmlFor="account-template" hint={template?.description ?? 'Adds the fields this kind of credential needs'}>
            <Controller
              control={control}
              name="template_id"
              render={({ field }) => (
                <Select
                  {...field}
                  id="account-template"
                  className="w-full"
                  allowClear
                  placeholder="None"
                  value={field.value || undefined}
                  loading={templates.isLoading}
                  onChange={(id?: string) => {
                    field.onChange(id);
                    const type = templates.data?.find((t) => t.id === id)?.secret_type;
                    if (type) setValue('secret_type', type);
                  }}
                  options={templates.data?.map((t) => ({ value: t.id, label: t.name }))}
                />
              )}
            />
          </FormField>
        )}
        <FormField label="Asset" htmlFor="account-target" required error={errors.target_id?.message}>
          <Controller
            control={control}
            name="target_id"
            render={({ field }) => (
              <Select
                {...field}
                id="account-target"
                className="w-full"
                value={field.value || undefined}
                disabled={editing}
                showSearch
                optionFilterProp="label"
                loading={targets.isLoading}
                status={errors.target_id ? 'error' : undefined}
                options={targets.data?.data?.map((t) => ({ value: t.id, label: `${t.name} (${t.address})` }))}
              />
            )}
          />
        </FormField>
        <FormField
          label="Folder"
          htmlFor="account-folder"
          required
          error={errors.safe_id?.message}
          hint={
            editing
              ? "Moving needs manage_accounts on both folders. Approval follows the folder's policy."
              : "Approval follows the folder's policy."
          }
        >
          <Controller
            control={control}
            name="safe_id"
            render={({ field }) => (
              <FolderSelect
                id="account-folder"
                value={field.value || undefined}
                onChange={(v) => field.onChange(v ?? '')}
                allowed={allowed}
                status={errors.safe_id ? 'error' : undefined}
              />
            )}
          />
        </FormField>
        <div className="grid grid-cols-2 gap-x-3">
          <FormField label="Username" htmlFor="account-username" required error={errors.username?.message}>
            <Controller
              control={control}
              name="username"
              render={({ field }) => (
                <Input {...field} id="account-username" disabled={editing} status={errors.username ? 'error' : undefined} />
              )}
            />
          </FormField>
          <FormField label="Secret type" htmlFor="account-secret-type">
            <Controller
              control={control}
              name="secret_type"
              render={({ field }) => (
                <Select {...field} id="account-secret-type" className="w-full" disabled={editing || !!template} options={SECRET_TYPES} />
              )}
            />
          </FormField>
        </div>
        {snmp && <SnmpSecretFields value={snmpSecret} onChange={setSnmpSecret} />}
        {!editing && !snmp && (
          <FormField
            label="Current secret"
            htmlFor="account-secret"
            hint="Optional; encrypted in the vault, never shown in lists"
            error={errors.secret?.message}
          >
            <Controller
              control={control}
              name="secret"
              render={({ field }) => (
                <SecretInput id="account-secret" multiline={secretType === 'ssh_key'} value={field.value ?? ''} onChange={field.onChange} />
              )}
            />
          </FormField>
        )}
        {template && <TemplateFieldInputs fields={template.fields} value={fieldValues} onChange={setFieldValues} />}
        <div className="grid grid-cols-2 gap-x-3">
          <FormField label="Exclusive" htmlFor="account-exclusive">
            <Controller
              control={control}
              name="exclusive_checkout"
              render={({ field }) => <Switch id="account-exclusive" checked={field.value} onChange={field.onChange} />}
            />
          </FormField>
          <FormField label="Max minutes" htmlFor="account-max-minutes" error={errors.max_checkout_minutes?.message}>
            <Controller
              control={control}
              name="max_checkout_minutes"
              render={({ field }) => (
                <InputNumber {...field} id="account-max-minutes" className="!w-full" min={1} max={1440} />
              )}
            />
          </FormField>
        </div>
        <FormField label="Description" htmlFor="account-description" error={errors.description?.message}>
          <Controller
            control={control}
            name="description"
            render={({ field }) => <Input.TextArea {...field} id="account-description" rows={2} />}
          />
        </FormField>
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" loading={creating || updating} onClick={handleSubmit(onSubmit)}>
            Save
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default AccountFormModal;
