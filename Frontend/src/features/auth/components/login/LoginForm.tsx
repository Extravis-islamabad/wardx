import { BankOutlined, LockOutlined, UserOutlined } from '@ant-design/icons';
import { zodResolver } from '@hookform/resolvers/zod';
import { useQuery } from '@tanstack/react-query';
import { Alert, Input } from 'antd';
import { useEffect, useState } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { Button, FormField } from '@/components';
import { useAuth } from '@/context/AuthContext';
import { loginFormDefaults, loginFormSchema, type LoginFormValues } from '@/features/auth/schemas/loginSchema';
import { takeSsoReturn } from '@/features/auth/ssoSecret';
import { authKeys } from '@/features/auth/hooks/authKeys';
import { authService } from '@/services/auth-services';
import { errorMessage } from '@/utils/notifyApiError';
import { SsoButtons } from './SsoButtons';

const TYPING_MS = 400;

const LAST_COMPANY = 'pamx.company';

// Only a convenience: a browser that keeps nothing still signs in.
const lastCompany = (): string => {
  try {
    return localStorage.getItem(LAST_COMPANY) ?? '';
  } catch {
    return '';
  }
};

const rememberCompany = (code: string) => {
  try {
    localStorage.setItem(LAST_COMPANY, code);
  } catch {
    // Nothing to do.
  }
};

/** Username + password step. Sign-in calls skip the toast, so the failure is worded above the form. */
export function LoginForm() {
  const { login, finishSso } = useAuth();
  const [returning, setReturning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const options = useQuery({
    queryKey: authKeys.options(),
    queryFn: async () => (await authService.options()).data,
  });
  const askCompany = !!options.data?.ask_company;
  const {
    control,
    handleSubmit,
    watch,
    formState: { errors, isSubmitting },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginFormSchema),
    defaultValues: { ...loginFormDefaults, company: lastCompany() },
  });

  const typed = watch('company').trim();
  // The buttons are the company's own; not asked for at every key.
  const [company, setCompany] = useState(typed);
  useEffect(() => {
    const timer = setTimeout(() => setCompany(typed), TYPING_MS);
    return () => clearTimeout(timer);
  }, [typed]);

  useEffect(() => {
    const back = takeSsoReturn();
    if (!back) return;
    if (!back.secret) {
      setError('This sign-in did not begin in this tab. Start again here.');
      return;
    }
    setReturning(true);
    finishSso(back.code, back.secret)
      .catch((e) => setError(errorMessage(e)))
      .finally(() => setReturning(false));
  }, [finishSso]);

  const onSubmit = async (values: LoginFormValues) => {
    setError(null);
    try {
      // A remembered company must not be sent while the field for it is not shown.
      await login(values.username, values.password, askCompany ? values.company : undefined);
      if (askCompany) rememberCompany(values.company);
    } catch (e) {
      setError(errorMessage(e));
    }
  };

  return (
    <>
      {error && <Alert className="!mb-2" type="error" showIcon title={error} />}
      <form onSubmit={handleSubmit(onSubmit)} noValidate>
        {askCompany && (
          <FormField
            label="Company"
            htmlFor="login-company"
            hint="Leave empty for the main company."
            error={errors.company?.message}
          >
            <Controller
              control={control}
              name="company"
              render={({ field }) => (
                <Input
                  {...field}
                  id="login-company"
                  prefix={<BankOutlined />}
                  autoComplete="organization"
                  placeholder="Company code"
                />
              )}
            />
          </FormField>
        )}
        <FormField label="Username" htmlFor="login-username" error={errors.username?.message}>
          <Controller
            control={control}
            name="username"
            render={({ field }) => (
              <Input
                {...field}
                id="login-username"
                prefix={<UserOutlined />}
                autoComplete="username"
                autoFocus
                status={errors.username ? 'error' : undefined}
              />
            )}
          />
        </FormField>
        <FormField label="Password" htmlFor="login-password" className="mb-6" error={errors.password?.message}>
          <Controller
            control={control}
            name="password"
            render={({ field }) => (
              <Input.Password
                {...field}
                id="login-password"
                prefix={<LockOutlined />}
                autoComplete="current-password"
                status={errors.password ? 'error' : undefined}
              />
            )}
          />
        </FormField>
        <Button variant="primary" type="submit" block loading={isSubmitting || returning}>
          Sign in
        </Button>
      </form>
      {options.isFetched && (
        <SsoButtons
          company={askCompany ? company : ''}
          disabled={isSubmitting || returning}
          onLeave={() => {
            setError(null);
            if (askCompany) rememberCompany(company);
          }}
          onError={setError}
        />
      )}
    </>
  );
}

export default LoginForm;
