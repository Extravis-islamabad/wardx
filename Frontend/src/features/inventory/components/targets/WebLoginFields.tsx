import { Collapse, Input, Select } from 'antd';
import { Controller, type Control, type FieldErrors } from 'react-hook-form';
import { FormField } from '@/components';
import type { TargetFormValues } from '@/features/inventory/schemas/targetSchema';

const SELECTORS = [
  { name: 'username_field', label: 'User name field', example: '#user' },
  { name: 'password_field', label: 'Password field', example: 'input[name=pwd]' },
  { name: 'submit_button', label: 'Sign-in button', example: '#login button' },
] as const;

interface WebLoginFieldsProps {
  control: Control<TargetFormValues>;
  errors: FieldErrors<TargetFormValues>;
}

/** How PAMX signs in to a web site before showing it. */
export function WebLoginFields({ control, errors }: WebLoginFieldsProps) {
  return (
    <>
      <FormField
        label="Sign-in page"
        htmlFor="target-web-path"
        hint="The part after the address, e.g. /login. Blank: the front page."
        error={errors.web_login?.path?.message}
      >
        <Controller
          control={control}
          name="web_login.path"
          render={({ field }) => <Input {...field} id="target-web-path" placeholder="/" />}
        />
      </FormField>
      <FormField
        label="Other hosts it may use"
        htmlFor="target-web-hosts"
        hint="Everything else is blocked. *.example.com means every host below it."
        error={errors.web_login?.hosts?.find?.((h) => h)?.message}
      >
        <Controller
          control={control}
          name="web_login.hosts"
          render={({ field }) => (
            <Select {...field} id="target-web-hosts" className="w-full" mode="tags" open={false} tokenSeparators={[',', ' ']} />
          )}
        />
      </FormField>
      <Collapse
        size="small"
        className="!mb-3"
        items={[
          {
            key: 'fields',
            label: 'If it does not sign in by itself',
            children: SELECTORS.map(({ name, label, example }) => (
              <FormField key={name} label={label} htmlFor={`target-web-${name}`} hint={`CSS selector, e.g. ${example}`}>
                <Controller
                  control={control}
                  name={`web_login.${name}`}
                  render={({ field }) => <Input {...field} id={`target-web-${name}`} maxLength={300} />}
                />
              </FormField>
            )),
          },
        ]}
      />
    </>
  );
}

export default WebLoginFields;
