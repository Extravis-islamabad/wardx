import { Card } from 'antd';
import { Navigate } from 'react-router-dom';
import { PageShell, Text } from '@/components';
import { ThemedLogo } from '@/components/layout/ThemedLogo';
import { ROUTES } from '@/constants/enums/routes';
import { useAuth } from '@/context/AuthContext';
import { rememberedPlace } from '@/lib/afterLogin';
import { LoginForm, MfaCodeStep } from '@/features/auth/components';

export default function Login() {
  const { user, secondStep } = useAuth();
  if (user) return <Navigate to={rememberedPlace() ?? ROUTES.HOME} replace />;

  return (
    <PageShell bare className="flex min-h-screen items-center justify-center p-4">
      <Card className="wx-surface w-full max-w-sm">
        <div className="mb-6 flex flex-col items-center gap-2">
          <h1 className="m-0">
            <ThemedLogo className="h-24 w-auto" />
          </h1>
          <Text as="span" variant="caption">
            Privileged access management
          </Text>
        </div>
        {secondStep ? <MfaCodeStep ask={secondStep} /> : <LoginForm />}
      </Card>
    </PageShell>
  );
}
