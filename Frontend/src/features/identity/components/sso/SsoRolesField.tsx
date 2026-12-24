import { Input, Select } from 'antd';
import { Controller, useFieldArray, type Control, type FieldErrors } from 'react-hook-form';
import { Button, FormField } from '@/components';
import { Role } from '@/constants/enums/auth';
import { DENY_DEFAULT_ROLE, ROLE_SHORT_OPTIONS } from '@/features/identity/constants';
import { useRoles } from '@/features/identity/hooks';
import { roleChoiceOptions } from '@/features/identity/roleChoice';
import type { SsoFormValues } from '@/features/identity/schemas/ssoSchema';

interface SsoRolesFieldProps {
  control: Control<SsoFormValues>;
  errors: FieldErrors<SsoFormValues>;
}

/** Which of the provider's groups get which role here. */
export function SsoRolesField({ control, errors }: SsoRolesFieldProps) {
  const roleOptions = roleChoiceOptions(useRoles().data);
  const mappings = useFieldArray({ control, name: 'role_mappings' });
  return (
    <>
      {mappings.fields.map((m, i) => (
        <div key={m.id} className="flex items-start gap-2">
          <FormField
            className="flex-1"
            label={i === 0 ? 'Group there' : undefined}
            htmlFor={`sso-group-${i}`}
            error={errors.role_mappings?.[i]?.group?.message}
          >
            <Controller
              control={control}
              name={`role_mappings.${i}.group`}
              render={({ field }) => <Input {...field} id={`sso-group-${i}`} placeholder="PAM-Admins" />}
            />
          </FormField>
          <FormField className="w-44" label={i === 0 ? 'Role here' : undefined} htmlFor={`sso-role-${i}`}>
            <Controller
              control={control}
              name={`role_mappings.${i}.role`}
              render={({ field }) => (
                <Select {...field} id={`sso-role-${i}`} className="w-full" options={roleOptions} />
              )}
            />
          </FormField>
          <Button
            className={i === 0 ? 'mt-7' : undefined}
            variant="danger"
            size="small"
            aria-label="Remove group"
            onClick={() => mappings.remove(i)}
          >
            Remove
          </Button>
        </div>
      ))}
      <Button
        className="mb-3"
        variant="admin"
        size="small"
        onClick={() => mappings.append({ group: '', role: Role.USER })}
      >
        Add a group
      </Button>
      <FormField label="People in none of these groups" htmlFor="sso-default-role">
        <Controller
          control={control}
          name="default_role"
          render={({ field }) => (
            <Select
              id="sso-default-role"
              className="w-full"
              value={field.value ?? DENY_DEFAULT_ROLE}
              onChange={(v: string) => field.onChange(v === DENY_DEFAULT_ROLE ? null : v)}
              options={[{ value: DENY_DEFAULT_ROLE, label: 'Refuse sign-in (recommended)' }, ...ROLE_SHORT_OPTIONS]}
            />
          )}
        />
      </FormField>
    </>
  );
}

export default SsoRolesField;
