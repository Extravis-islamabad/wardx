import { zodResolver } from '@hookform/resolvers/zod';
import { Input, InputNumber, Modal, Select, Switch } from 'antd';
import { useEffect } from 'react';
import { Controller, useForm, useWatch } from 'react-hook-form';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import {
  API_SSL_DEFAULT_PORT,
  CLOUDS,
  ORACLE,
  SAP,
  PLATFORMS,
  Protocol,
  changesOverSsh,
  onlyProtocol,
  usesTlsApi,
} from '@/constants/enums/inventory';
import { useSaveTarget } from '@/features/inventory/hooks';
import { ChangerSelect } from '@/features/changers/components/ChangerSelect';
import { SiteSelect } from '@/features/inventory/components/sites/SiteSelect';
import { WebLoginFields } from '@/features/inventory/components/targets/WebLoginFields';
import {
  targetFormSchema,
  targetFormValuesFrom,
  targetPayloadFrom,
  usesWrittenChanger,
  type TargetFormValues,
} from '@/features/inventory/schemas/targetSchema';
import type { Target } from '@/services/inventory-services';
import { notify } from '@/utils/notify';

const PROTOCOL_OPTIONS = Object.values(Protocol).map((p) => ({ value: p, label: p.toUpperCase() }));

interface TargetFormModalProps {
  open: boolean;
  /** When set, the modal edits this target; otherwise it adds one. */
  target?: Target | null;
  onClose: () => void;
}

export function TargetFormModal({ open, target, onClose }: TargetFormModalProps) {
  const { mutateAsync: saveTarget, isPending } = useSaveTarget();
  const {
    control,
    handleSubmit,
    reset,
    setValue,
    formState: { errors },
  } = useForm<TargetFormValues>({
    resolver: zodResolver(targetFormSchema),
    defaultValues: targetFormValuesFrom(target),
  });

  const platform = useWatch({ control, name: 'platform' });
  const protocol = useWatch({ control, name: 'protocol' });

  useEffect(() => {
    if (open) reset(targetFormValuesFrom(target));
  }, [open, target, reset]);

  const onSubmit = async (values: TargetFormValues) => {
    try {
      await saveTarget({ id: target?.id, payload: targetPayloadFrom(values, target) });
      notify.success(target ? 'Asset updated' : 'Asset added');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal
      open={open}
      title={<ModalTitle>{target ? `Edit ${target.name}` : 'Add asset'}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="px-2 border-0">
        <FormField label="Name" htmlFor="target-name" required error={errors.name?.message}>
          <Controller
            control={control}
            name="name"
            render={({ field }) => (
              <Input {...field} id="target-name" status={errors.name ? 'error' : undefined} />
            )}
          />
        </FormField>
        <FormField label="Address (IP or hostname)" htmlFor="target-address" required error={errors.address?.message}>
          <Controller
            control={control}
            name="address"
            render={({ field }) => (
              <Input {...field} id="target-address" status={errors.address ? 'error' : undefined} />
            )}
          />
        </FormField>
        <FormField
          label="Remote network"
          htmlFor="target-site"
          hint={CLOUDS[platform] ? 'Where the computers found in this cloud are' : 'The address is looked up there'}
        >
          <Controller
            control={control}
            name="site_id"
            render={({ field }) => <SiteSelect id="target-site" value={field.value} onChange={field.onChange} />}
          />
        </FormField>
        <FormField
          label="Platform"
          htmlFor="target-platform"
          required
          error={errors.platform?.message}
          hint={CLOUDS[platform] && `Its credential is ${CLOUDS[platform].login}.${platform === 'azure' ? ' The address is the tenant, like contoso.onmicrosoft.com.' : ''}`}
        >
          <Controller
            control={control}
            name="platform"
            render={({ field }) => (
              <Select
                {...field}
                id="target-platform"
                className="w-full"
                options={PLATFORMS}
                showSearch
                optionFilterProp="label"
                onChange={(next: string) => {
                  const only = onlyProtocol(next) ?? (onlyProtocol(platform) && Protocol.SSH);
                  if (only) setValue('protocol', only);
                  if (CLOUDS[next]?.address) setValue('address', CLOUDS[next].address);
                  field.onChange(next);
                }}
              />
            )}
          />
        </FormField>
        <div className="grid grid-cols-2 gap-x-3">
          <FormField label="Protocol" htmlFor="target-protocol" error={errors.protocol?.message}>
            <Controller
              control={control}
              name="protocol"
              render={({ field }) => (
                <Select {...field} id="target-protocol" className="w-full" options={PROTOCOL_OPTIONS} />
              )}
            />
          </FormField>
          <FormField label="Port" htmlFor="target-port" hint="Blank = protocol default" error={errors.port?.message}>
            <Controller
              control={control}
              name="port"
              render={({ field }) => (
                <InputNumber {...field} id="target-port" className="!w-full" min={1} max={65535} />
              )}
            />
          </FormField>
        </div>
        {platform === SAP && (
          <FormField
            label="Client"
            htmlFor="target-client"
            hint="Three digits, like 100. PAMX uses the service /sap/bc/soap/rfc, which has to be active (transaction SICF)."
            error={errors.database?.message}
          >
            <Controller
              control={control}
              name="database"
              render={({ field }) => <Input {...field} id="target-client" maxLength={3} />}
            />
          </FormField>
        )}
        {platform === ORACLE && (
          <FormField
            label="Service name"
            htmlFor="target-database"
            hint="Like orclpdb1.example.com; lsnrctl services lists them. PAMX signs in over TLS (TCPS) only."
            error={errors.database?.message}
          >
            <Controller control={control} name="database" render={({ field }) => <Input {...field} id="target-database" />} />
          </FormField>
        )}
        {protocol === Protocol.HTTPS && <WebLoginFields control={control} errors={errors} />}
        {usesTlsApi(platform) && (
          <div className="grid grid-cols-2 gap-x-3">
            <FormField
              label="API-SSL port"
              htmlFor="target-api-port"
              hint={`Blank = ${API_SSL_DEFAULT_PORT}. Passwords change only over API-SSL with a pinned certificate.`}
              error={errors.api_port?.message}
            >
              <Controller
                control={control}
                name="api_port"
                render={({ field }) => (
                  <InputNumber {...field} id="target-api-port" className="!w-full" min={1} max={65535} />
                )}
              />
            </FormField>
            <FormField
              label="API is TLS (API-SSL)"
              htmlFor="target-api-tls"
              hint="Off: the device offers only the cleartext API (8728). It can be vaulted, never rotated."
            >
              <Controller
                control={control}
                name="api_tls"
                render={({ field }) => <Switch id="target-api-tls" checked={field.value} onChange={field.onChange} />}
              />
            </FormField>
          </div>
        )}
        {changesOverSsh({ platform, protocol }) && (
          <FormField
            label="SSH port for password changes"
            htmlFor="target-ssh-port"
            hint="Blank = 22. PAMX changes local Windows passwords through the machine's own OpenSSH Server."
            error={errors.api_port?.message}
          >
            <Controller
              control={control}
              name="api_port"
              render={({ field }) => (
                <InputNumber {...field} id="target-ssh-port" className="!w-full" min={1} max={65535} />
              )}
            />
          </FormField>
        )}
        {usesWrittenChanger({ platform, protocol }) && (
          <FormField
            label="Password changer"
            htmlFor="target-changer"
            hint="Written under Setup, Password changers, for systems PAMX does not know"
          >
            <Controller
              control={control}
              name="changer_id"
              render={({ field }) => <ChangerSelect id="target-changer" value={field.value} onChange={field.onChange} />}
            />
          </FormField>
        )}
        <FormField label="Tags" htmlFor="target-tags">
          <Controller
            control={control}
            name="tags"
            render={({ field }) => (
              <Select {...field} id="target-tags" className="w-full" mode="tags" tokenSeparators={[',']} />
            )}
          />
        </FormField>
        <FormField
          label="Password rotation allowed"
          htmlFor="target-rotation"
          hint={
            target?.non_rotatable_reason
              ? `This asset is ${target.non_rotatable_reason}.`
              : 'Off by default. PAMX also needs rotation switched on (WARDX_ROTATION_ENABLED).'
          }
        >
          <Controller
            control={control}
            name="rotation_allowed"
            render={({ field }) => (
              <Switch id="target-rotation" checked={field.value} onChange={field.onChange} />
            )}
          />
        </FormField>
        <div className="grid grid-cols-2 gap-x-3">
          <FormField label="Min password length" htmlFor="target-minlen" hint="Blank: platform default" error={errors.min_length?.message}>
            <Controller
              control={control}
              name="min_length"
              render={({ field }) => <InputNumber {...field} id="target-minlen" className="!w-full" min={12} max={128} />}
            />
          </FormField>
          <FormField label="Max password length (device cap)" htmlFor="target-maxlen" hint="e.g. older IOS: 25" error={errors.max_length?.message}>
            <Controller
              control={control}
              name="max_length"
              render={({ field }) => <InputNumber {...field} id="target-maxlen" className="!w-full" min={12} max={128} />}
            />
          </FormField>
        </div>
        <FormField label="Description" htmlFor="target-description" error={errors.description?.message}>
          <Controller
            control={control}
            name="description"
            render={({ field }) => <Input.TextArea {...field} id="target-description" rows={2} />}
          />
        </FormField>
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" loading={isPending} onClick={handleSubmit(onSubmit)}>
            Save
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default TargetFormModal;
