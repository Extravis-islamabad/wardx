import { LoginOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { Divider } from 'antd';
import { useState } from 'react';
import { Button } from '@/components';
import { authKeys } from '@/features/auth/hooks/authKeys';
import { newSsoSecret } from '@/features/auth/ssoSecret';
import { authService } from '@/services/auth-services';
import { errorMessage } from '@/utils/notifyApiError';

interface SsoButtonsProps {
  company: string;
  disabled: boolean;
  onLeave: () => void;
  onError: (message: string) => void;
}

/** One button for each identity provider of the company. */
export function SsoButtons({ company, disabled, onLeave, onError }: SsoButtonsProps) {
  const [leaving, setLeaving] = useState<string | null>(null);
  const providers = useQuery({
    queryKey: authKeys.sso(company),
    queryFn: async () => (await authService.ssoOptions(company)).data,
    retry: false,
  });
  if (!providers.data?.length) return null;

  const go = async (id: string) => {
    setLeaving(id);
    onLeave();
    try {
      const { data } = await authService.ssoStart(id, await newSsoSecret(), company);
      window.location.assign(data.url);
    } catch (e) {
      onError(errorMessage(e));
      setLeaving(null);
    }
  };

  return (
    <>
      <Divider plain>or</Divider>
      <div className="flex flex-col gap-2">
        {providers.data.map((p) => (
          <Button
            key={p.id}
            variant="admin"
            block
            icon={<LoginOutlined />}
            loading={leaving === p.id}
            disabled={disabled || (!!leaving && leaving !== p.id)}
            onClick={() => void go(p.id)}
          >
            Sign in with {p.name}
          </Button>
        ))}
      </div>
    </>
  );
}

export default SsoButtons;
