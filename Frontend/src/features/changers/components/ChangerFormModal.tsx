import { zodResolver } from '@hookform/resolvers/zod';
import { Alert, Input, Modal } from 'antd';
import { useEffect } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import {
  changerFormSchema,
  changerFormValues,
  changerPayload,
  type ChangerFormValues,
} from '@/features/changers/changerSchema';
import { useSaveChanger } from '@/features/changers/hooks';
import type { PasswordChanger } from '@/services/inventory-services';
import { notify } from '@/utils/notify';
import { LinesEditor } from './LinesEditor';

interface ChangerFormModalProps {
  open: boolean;
  /** What the form starts from; without an id it becomes a new one. */
  changer: PasswordChanger | null;
  onClose: () => void;
}

const LISTS = [
  { name: 'setup', label: 'After signing in', hint: 'Commands, one per line; for example to switch paging off.' },
  { name: 'errors', label: 'Refused when it says', hint: 'One text per line. Any of them stops the change.' },
  { name: 'success', label: 'Changed when it says', hint: 'Optional, one text per line.' },
] as const;

const LISTING = [
  { name: 'list_send', label: 'List the accounts', hint: 'Optional, for Discovery: the command that shows them.' },
  { name: 'list_line', label: 'A line looks like', hint: 'Like user {username} role {any}' },
  { name: 'list_admin', label: 'Privileged when it has', hint: 'Optional, like role admin' },
] as const;

const PARTS = [
  {
    name: 'change',
    label: 'The account changes its own password',
    hint: 'Use {current}, {new} and {username}. Leave empty if the system cannot do this.',
  },
  {
    name: 'reset',
    label: 'Another administrator resets it',
    hint: 'Runs as the reconcile account. Use {username} and {new}.',
  },
  { name: 'save', label: 'Save the configuration', hint: 'Only if a change is lost after a restart.' },
] as const;

export function ChangerFormModal({ open, changer, onClose }: ChangerFormModalProps) {
  const { mutateAsync: save, isPending } = useSaveChanger();
  const {
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<ChangerFormValues>({ resolver: zodResolver(changerFormSchema), defaultValues: changerFormValues(null) });
  const editing = !!changer?.id;

  useEffect(() => {
    if (open) reset(changerFormValues(changer));
  }, [open, changer, reset]);

  const onSubmit = async (values: ChangerFormValues) => {
    try {
      await save({ id: changer?.id || null, payload: changerPayload(values) });
      notify.success(editing ? 'Password changer saved' : 'Password changer created');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal
      open={open}
      width={920}
      title={<ModalTitle>{editing ? `Edit ${changer?.name}` : 'New password changer'}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="border-0 px-2">
        <Alert
          type="info"
          showIcon
          className="!mb-3"
          title="PAMX types these lines on the system over SSH, then signs in with the new password to prove it. Never write a real password here."
        />
        {editing && !!changer?.target_count && (
          <Alert
            type="warning"
            showIcon
            className="!mb-3"
            title={`${changer.target_count} targets use this. Their next change uses what you save.`}
          />
        )}
        <div className="grid grid-cols-1 gap-x-3 md:grid-cols-2">
          <FormField label="Name" htmlFor="changer-name" required error={errors.name?.message}>
            <Controller
              control={control}
              name="name"
              render={({ field }) => <Input {...field} id="changer-name" status={errors.name ? 'error' : undefined} />}
            />
          </FormField>
          <FormField
            label="Prompt ends with"
            htmlFor="changer-prompt"
            required
            hint="Every character the prompt can end with, like >#$"
            error={errors.prompt_ends?.message}
          >
            <Controller
              control={control}
              name="prompt_ends"
              render={({ field }) => (
                <Input
                  {...field}
                  id="changer-prompt"
                  className="font-mono"
                  status={errors.prompt_ends ? 'error' : undefined}
                />
              )}
            />
          </FormField>
        </div>
        <FormField label="Description" htmlFor="changer-description" error={errors.description?.message}>
          <Controller
            control={control}
            name="description"
            render={({ field }) => <Input {...field} id="changer-description" />}
          />
        </FormField>
        {PARTS.map((p) => (
          <FormField key={p.name} label={p.label} hint={p.hint} error={errors[p.name]?.message}>
            <LinesEditor part={p.name} control={control} errors={errors} />
          </FormField>
        ))}
        <div className="grid grid-cols-1 gap-x-3 md:grid-cols-3">
          {LISTS.map((l) => (
            <FormField key={l.name} label={l.label} htmlFor={`changer-${l.name}`} hint={l.hint}>
              <Controller
                control={control}
                name={l.name}
                render={({ field }) => (
                  <Input.TextArea {...field} id={`changer-${l.name}`} rows={3} className="font-mono" />
                )}
              />
            </FormField>
          ))}
        </div>
        <div className="grid grid-cols-1 gap-x-3 md:grid-cols-3">
          {LISTING.map((l) => (
            <FormField key={l.name} label={l.label} htmlFor={`changer-${l.name}`} hint={l.hint} error={errors[l.name]?.message}>
              <Controller
                control={control}
                name={l.name}
                render={({ field }) => (
                  <Input
                    {...field}
                    id={`changer-${l.name}`}
                    className="font-mono"
                    status={errors[l.name] ? 'error' : undefined}
                  />
                )}
              />
            </FormField>
          ))}
        </div>
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" loading={isPending} onClick={handleSubmit(onSubmit)}>
            {editing ? 'Save changer' : 'Create changer'}
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default ChangerFormModal;
