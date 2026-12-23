import { Descriptions, Skeleton } from 'antd';
import { useEffect } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { ErrorState, PageShell, SectionCard } from '@/components';
import { FolderTrail } from '@/components/layout/FolderTrail';
import { platformLabel, SECRET_TYPES } from '@/constants/enums/inventory';
import { ROUTES } from '@/constants/enums/routes';
import { AccountActions } from '@/features/inventory/components/accounts/AccountActions';
import { AccountHealth } from '@/features/inventory/components/accounts/AccountHealth';
import { StarButton } from '@/features/inventory/components/accounts/StarButton';
import { useAccount, useNoteAccountOpened } from '@/features/inventory/hooks';
import { useFolders } from '@/features/safes/hooks';
import { fmtTime, fromNow } from '@/utils/format';
import { useAccountDialogs } from './useAccountDialogs';

/** One account: what it is, how it may be used, and the state of its secret. */
export default function AccountDetail() {
  const { accountId = '' } = useParams();
  const navigate = useNavigate();
  const query = useAccount(accountId);
  const folders = useFolders();
  const account = query.data;
  const { mutate: noteOpened } = useNoteAccountOpened();
  const { actions, dialogs } = useAccountDialogs({
    accounts: account ? [account] : undefined,
    onDeleted: () => navigate(ROUTES.ACCOUNTS),
  });

  const loadedId = account?.id;
  useEffect(() => {
    if (loadedId) noteOpened(loadedId);
  }, [loadedId, noteOpened]);

  if (query.isError) {
    return (
      <PageShell title="Account">
        <ErrorState error={query.error} title="Couldn't load this account" onRetry={() => void query.refetch()} />
      </PageShell>
    );
  }
  if (!account) {
    return (
      <PageShell title="Account">
        <Skeleton active />
      </PageShell>
    );
  }

  const name = `${account.username} on ${account.target.name}`;
  const permissions = folders.data?.find((f) => f.id === account.safe.id)?.my_permissions;

  return (
    <PageShell
      title={name}
      description={account.description ?? undefined}
      actions={
        <>
          <div className="mr-auto flex items-center gap-1">
            <StarButton account={account} />
            <FolderTrail folderId={account.safe.id} leaf={account.username} />
          </div>
          <AccountActions account={account} permissions={permissions} {...actions} />
        </>
      }
    >
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        <SectionCard title="Account">
          <Descriptions size="small" column={1}>
            <Descriptions.Item label="Username">{account.username}</Descriptions.Item>
            <Descriptions.Item label="Target">{account.target.name}</Descriptions.Item>
            <Descriptions.Item label="Address">{account.target.address}</Descriptions.Item>
            <Descriptions.Item label="Platform">{platformLabel(account.target.platform)}</Descriptions.Item>
            <Descriptions.Item label="Secret type">
              {SECRET_TYPES.find((t) => t.value === account.secret_type)?.label ?? account.secret_type}
            </Descriptions.Item>
            <Descriptions.Item label="Added">{fmtTime(account.created_at)}</Descriptions.Item>
          </Descriptions>
        </SectionCard>
        <SectionCard title="Access rules">
          <Descriptions size="small" column={1}>
            <Descriptions.Item label="Approval">{account.requires_approval ? 'Required' : 'Not needed'}</Descriptions.Item>
            <Descriptions.Item label="Shared use">
              {account.exclusive_checkout ? 'One person at a time' : 'Several people at once'}
            </Descriptions.Item>
            <Descriptions.Item label="Longest check-out">{account.max_checkout_minutes} minutes</Descriptions.Item>
            <Descriptions.Item label="In use now">{account.active_checkouts || 'No'}</Descriptions.Item>
          </Descriptions>
        </SectionCard>
        <SectionCard title="Secret health">
          <Descriptions size="small" column={1}>
            <Descriptions.Item label="State">
              <AccountHealth account={account} />
            </Descriptions.Item>
            <Descriptions.Item label="Stored version">
              {account.has_secret ? `${account.secret_version}, ${fromNow(account.secret_updated_at)}` : 'None'}
            </Descriptions.Item>
            <Descriptions.Item label="Last verified">{fromNow(account.last_verified_at)}</Descriptions.Item>
            <Descriptions.Item label="Last rotated">{fromNow(account.last_rotated_at)}</Descriptions.Item>
            <Descriptions.Item label="Rotates after use">{account.rotate_after_use ? 'Yes' : 'No'}</Descriptions.Item>
          </Descriptions>
        </SectionCard>
      </div>
      {dialogs}
    </PageShell>
  );
}
