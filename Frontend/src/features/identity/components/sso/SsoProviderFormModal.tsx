import { zodResolver } from '@hookform/resolvers/zod';
import { Input, InputNumber, Modal, Segmented, Switch, Typography, Upload } from 'antd';
import { useEffect, type ReactNode } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { useReadSsoMetadata, useSaveSsoProvider } from '@/features/identity/hooks';
import {
  CLAIMS,
  SSO_KIND_OPTIONS,
  ssoAddresses,
  ssoFormSchema,
  ssoFormValues,
  ssoPayload,
  type SsoFormValues,
} from '@/features/identity/schemas/ssoSchema';
import type { SsoProvider } from '@/services/identity-services';
import { notify } from '@/utils/notify';
import { SsoRolesField } from './SsoRolesField';

interface SsoProviderFormModalProps {
  open: boolean;
  provider: SsoProvider | null;
  onClose: () => void;
}

type TextName =
  | 'name'
  | 'console_url'
  | 'issuer'
  | 'client_id'
  | 'client_secret'
  | 'scopes'
  | 'ca_pem'
  | 'sign_in_url'
  | 'certificates'
  | keyof (typeof CLAIMS)['oidc'];
type SwitchName = 'enabled' | 'link_existing' | 'mfa_done';

const Heading = ({ children }: { children: ReactNode }) => (
  <Typography.Title level={5} className="!mt-4 !mb-2">
    {children}
  </Typography.Title>
);

export function SsoProviderFormModal({ open, provider, onClose }: SsoProviderFormModalProps) {
  const { mutateAsync: save, isPending } = useSaveSsoProvider();
  const { mutateAsync: readMetadata, isPending: reading } = useReadSsoMetadata();
  const {
    control,
    handleSubmit,
    reset,
    setValue,
    watch,
    formState: { errors },
  } = useForm<SsoFormValues>({ resolver: zodResolver(ssoFormSchema), defaultValues: ssoFormValues(null) });
  const kind = watch('kind');
  const oidc = kind === 'oidc';

  useEffect(() => {
    if (open) reset(ssoFormValues(provider));
  }, [open, provider, reset]);

  const fillClaims = (preset: keyof typeof CLAIMS) =>
    (Object.entries(CLAIMS[preset]) as [keyof (typeof CLAIMS)['oidc'], string][]).forEach(([k, v]) => setValue(k, v));

  const takeMetadata = async (file: File) => {
    try {
      const found = await readMetadata(await file.text());
      setValue('issuer', found.issuer, { shouldValidate: true });
      setValue('sign_in_url', found.sign_in_url, { shouldValidate: true });
      setValue('certificates', found.certificates, { shouldValidate: true });
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  const onSubmit = async (values: SsoFormValues) => {
    try {
      await save({ id: provider?.id ?? null, payload: ssoPayload(values) });
      notify.success(provider ? 'Provider saved' : 'Provider added');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  const text = (
    name: TextName,
    label: string,
    { placeholder, hint, required, as }: { placeholder?: string; hint?: ReactNode; required?: boolean; as?: 'pem' | 'secret' } = {},
  ) => (
    <FormField label={label} htmlFor={`sso-${name}`} required={required} hint={hint} error={errors[name]?.message}>
      <Controller
        control={control}
        name={name}
        render={({ field }) => {
          const props = { ...field, id: `sso-${name}`, placeholder, status: errors[name] ? ('error' as const) : undefined };
          if (as === 'pem')
            return <Input.TextArea {...props} rows={3} className="font-mono" placeholder="-----BEGIN CERTIFICATE-----" />;
          if (as === 'secret') return <Input.Password {...props} autoComplete="new-password" />;
          return <Input {...props} autoComplete="off" />;
        }}
      />
    </FormField>
  );
  const toggle = (name: SwitchName, label: string, hint: string) => (
    <FormField label={label} htmlFor={`sso-${name}`} hint={hint}>
      <Controller
        control={control}
        name={name}
        render={({ field }) => <Switch id={`sso-${name}`} checked={field.value} onChange={field.onChange} />}
      />
    </FormField>
  );

  return (
    <Modal
      open={open}
      width={680}
      title={<ModalTitle>{provider ? `Edit ${provider.name}` : 'New identity provider'}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="border-0 px-2">
        <FormField label="Kind" htmlFor="sso-kind">
          <Controller
            control={control}
            name="kind"
            render={({ field }) => (
              <Segmented
                id="sso-kind"
                value={field.value}
                disabled={!!provider}
                onChange={(v) => {
                  field.onChange(v);
                  fillClaims(v as SsoFormValues['kind']);
                }}
                options={SSO_KIND_OPTIONS}
              />
            )}
          />
        </FormField>
        {text('name', 'Name', { placeholder: 'Company account', required: true, hint: 'On the button of the sign-in page.' })}
        {text('console_url', "This console's address", {
          required: true,
          hint: 'As people open it. The provider sends them back here, so it has to be https.',
        })}

        <Heading>1. At the provider, enter</Heading>
        {ssoAddresses(kind, watch('console_url')).map((a) => (
          <div key={a.label} className="mb-2">
            <div className="text-xs opacity-65">{a.label}</div>
            <Typography.Text copyable className="font-mono break-all">
              {a.value}
            </Typography.Text>
          </div>
        ))}

        <Heading>2. From the provider</Heading>
        {oidc ? (
          <>
            {text('issuer', 'Issuer', {
              required: true,
              placeholder: 'https://login.microsoftonline.com/<tenant>/v2.0',
              hint: 'Everything else is read from its discovery document.',
            })}
            <div className="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
              {text('client_id', 'Client ID', { required: true })}
              {text('client_secret', 'Client secret', {
                required: !provider,
                as: 'secret',
                hint: provider ? 'Leave empty to keep it. A new issuer needs it again.' : 'Stored encrypted and never shown.',
              })}
            </div>
            {text('scopes', 'Scopes', { hint: 'Some providers send groups only with a scope of their own.' })}
            {text('ca_pem', 'Certificate authority (optional)', {
              as: 'pem',
              hint: 'For a provider with a certificate of your own authority.',
            })}
          </>
        ) : (
          <>
            <Upload
              accept=".xml,text/xml,application/xml"
              showUploadList={false}
              beforeUpload={(file) => {
                void takeMetadata(file);
                return false;
              }}
            >
              <Button className="mb-3" variant="admin" size="small" loading={reading}>
                Fill in from its metadata file
              </Button>
            </Upload>
            {text('issuer', 'Entity ID of the provider', { required: true })}
            {text('sign_in_url', 'Sign-in address', { required: true, hint: 'The one for HTTP redirect.' })}
            {text('certificates', 'Signing certificate', {
              as: 'pem',
              required: true,
              hint: 'Several one after another while the provider changes to a new one.',
            })}
          </>
        )}

        <Heading>3. Who they are</Heading>
        {!oidc && (
          <Button className="mb-3" variant="admin" size="small" onClick={() => fillClaims('microsoft')}>
            Names used by Microsoft Entra ID and AD FS
          </Button>
        )}
        <div className="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
          {text('claim_username', oidc ? 'Claim with the user name' : 'Attribute with the user name', {
            required: oidc,
            hint: oidc ? undefined : 'Empty: the NameID.',
          })}
          {text('claim_groups', oidc ? 'Claim with the groups' : 'Attribute with the groups')}
          {text('claim_email', oidc ? 'Claim with the e-mail address' : 'Attribute with the e-mail address')}
          {text('claim_name', oidc ? 'Claim with the full name' : 'Attribute with the full name')}
        </div>
        <SsoRolesField control={control} errors={errors} />

        <Heading>4. Signing in</Heading>
        {toggle(
          'mfa_done',
          'The provider asks for a second factor',
          'Then PAMX does not ask again. Turn it on only if everyone is asked there.',
        )}
        {toggle(
          'link_existing',
          'Take over PAMX users of the same name',
          'They keep their role. Whoever chooses user names at the provider then decides who signs in as them.',
        )}
        <FormField
          label="Ask the provider again after (hours)"
          htmlFor="sso-session_hours"
          hint="Someone removed there can stay signed in here for that long."
          error={errors.session_hours?.message}
        >
          <Controller
            control={control}
            name="session_hours"
            render={({ field }) => <InputNumber {...field} id="sso-session_hours" min={1} max={168} />}
          />
        </FormField>
        {toggle('enabled', 'Active', 'Off: no button on the sign-in page.')}
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" loading={isPending} onClick={handleSubmit(onSubmit)}>
            {provider ? 'Save provider' : 'Add provider'}
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default SsoProviderFormModal;
