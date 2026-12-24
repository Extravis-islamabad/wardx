import { useMutation } from '@tanstack/react-query';
import { Modal, Typography } from 'antd';
import { useEffect } from 'react';
import { AuthSource } from '@/constants/enums/auth';
import { Box, Button, ModalFooter, ModalTitle, Text } from '@/components';
import { useAuth } from '@/context/AuthContext';
import { useGatewayInfo } from '@/features/sessions/hooks';
import { authService } from '@/services/auth-services';
import type { Account } from '@/services/inventory-services';

/** How to reach an account through the SSH gateway with the vaulted credential. */
export function ConnectModal({ account, onClose }: { account: Account | null; onClose: () => void }) {
  const { user } = useAuth();
  const info = useGatewayInfo();
  const once = useMutation({ mutationFn: async () => (await authService.gatewayPassword()).data });
  const { reset } = once;
  useEffect(() => reset(), [account, reset]);
  const viaProvider = user?.auth_source === AuthSource.SSO;
  const command =
    info.data && account
      ? `ssh -p ${info.data.port} ${user?.username}%${account.username}%${account.target?.name}@${info.data.host}`
      : '';

  return (
    <Modal
      open={!!account}
      title={<ModalTitle>{`Connect to ${account?.username}@${account?.target?.name}`}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="px-2 border-0">
        <Text className="mb-3">
          {viaProvider
            ? 'Run this in your terminal and sign in with a one-time password:'
            : 'Run this in your terminal and sign in with your PAMX password:'}
        </Text>
        <Typography.Paragraph code copyable className="!text-base">
          {command}
        </Typography.Paragraph>
        {once.data ? (
          <div className="mb-3">
            <Typography.Text code copyable>
              {once.data.password}
            </Typography.Text>
            <div className="text-xs opacity-65">Works once, within 5 minutes, from this address.</div>
          </div>
        ) : (
          <Button
            className="mb-3"
            variant={viaProvider ? 'primary' : 'admin'}
            size="small"
            loading={once.isPending}
            onClick={() => once.mutate()}
          >
            {viaProvider ? 'Get a one-time password' : 'Or get a one-time password'}
          </Button>
        )}
        <Text variant="caption">
          The gateway logs you in with the vaulted credential; you never see it. The session is recorded and command
          policy applies.{' '}
          {account?.requires_approval
            ? 'This account needs an approved request first.'
            : 'The account is checked out for the session and checked back in when you disconnect.'}
        </Text>
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Close
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default ConnectModal;
