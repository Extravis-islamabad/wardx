import { useEffect } from 'react';
import { useParams } from 'react-router-dom';
import { ErrorState } from '@/components';
import { PageLoader } from '@/components/SuspenseBoundary';
import { useAccount } from '@/features/inventory/hooks';
import { DesktopScreen } from '@/features/sessions/components';

/** One account's remote desktop in a tab of its own. */
export default function RemoteDesktop() {
  const { accountId = '' } = useParams();
  const { data: account, isLoading } = useAccount(accountId);
  const title = account ? `${account.username} on ${account.target?.name}` : '';

  useEffect(() => {
    if (title) document.title = `${title} · PAMX`;
  }, [title]);

  if (isLoading) return <PageLoader />;
  if (!account) return <ErrorState title="This account does not exist, or you may not see it." />;
  return <DesktopScreen accountId={account.id} title={title} />;
}
