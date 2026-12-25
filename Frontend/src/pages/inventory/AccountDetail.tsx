import { Descriptions, Skeleton } from 'antd';
import { useEffect } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { ErrorState, PageShell, SectionCard } from '@/components';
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
      <PageShell title="Credential">
        <ErrorState error={query.error} title="Couldn't load this credential" onRetry={() => void query.refetch()} />
      </PageShell>
    );
  }
  if (!account) {
    return (
      <PageShell title="Credential">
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
          <StarButton account={account} />
          <AccountActions account={account} permissions={permissions} {...actions} />
        </>
      }
    >
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        <SectionCard title="Credential">
          <Descriptions size="small" column={1}>
            <Descriptions.Item label="Username">{account.username}</Descriptions.Item>
            <Descriptions.Item label={account.personal ? 'Name' : 'Asset'}>{account.target.name}</Descriptions.Item>
            <Descriptions.Item label="Address">{account.target.address}</Descriptions.Item>
            {!account.personal && (
              <Descriptions.Item label="Platform">{platformLabel(account.target.platform)}</Descriptions.Item>
            )}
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
            <Descriptions.Item label="Extra lock">{account.extra_lock ?? 'No'}</Descriptions.Item>
            <Descriptions.Item label="Longest use">{account.max_checkout_minutes} minutes</Descriptions.Item>
            <Descriptions.Item label="In use now">{account.active_checkouts || 'No'}</Descriptions.Item>
          </Descriptions>
        </SectionCard>
        <SectionCard title="Password health">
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
      {account.template && (
        <SectionCard title={account.template.name}>
          <Descriptions size="small" column={{ xs: 1, lg: 2 }}>
            {account.fields.map((f) => (
              <Descriptions.Item key={f.key} label={f.label}>
                {!f.filled ? (
                  '—'
                ) : f.secret ? (
                  <span className="opacity-65">Stored; get access to see it</span>
                ) : f.kind === 'url' ? (
                  <a href={f.value ?? undefined} target="_blank" rel="noopener noreferrer">
                    {f.value}
                  </a>
                ) : (
                  <span className="whitespace-pre-wrap">{f.value}</span>
                )}
              </Descriptions.Item>
            ))}
          </Descriptions>
        </SectionCard>
      )}
      {dialogs}
    </PageShell>
  );
}
