import { Segmented } from 'antd';
import { useState } from 'react';
import { ConfirmModal, PageShell } from '@/components';
import { CheckoutStatus } from '@/constants/enums/access';
import { PERMISSIONS } from '@/constants/enums/permissions';
import { useAuth } from '@/context/AuthContext';
import { usePagination } from '@/hooks';
import { CheckoutsTable, RevealModal } from '@/features/access/components';
import { CheckoutScope } from '@/features/access/constants';
import { useCheckin, useCheckouts } from '@/features/access/hooks';
import type { Checkout } from '@/services/access-services';
import { notify } from '@/utils/notify';
import CheckoutKpis from '@/features/access/components/checkouts/CheckoutKpis';

export default function Checkouts() {
  const { user, canAccess } = useAuth();
  const canSeeAll = canAccess({ permission: PERMISSIONS.CHECKOUTS_VIEW_ALL });
  const canRevoke = canAccess({ permission: PERMISSIONS.CHECKOUTS_REVOKE });
  const canUse = canAccess({ permission: PERMISSIONS.ACCESS_USE });
  const [scope, setScope] = useState<CheckoutScope>(canUse ? CheckoutScope.MINE_ACTIVE : CheckoutScope.ALL_ACTIVE);
  const [revealing, setRevealing] = useState<Checkout | null>(null);
  const [checkingIn, setCheckingIn] = useState<Checkout | null>(null);
  const { page, page_size, setPage, paginationFor } = usePagination();
  const checkouts = useCheckouts({
    page,
    page_size,
    mine: scope === CheckoutScope.MINE_ACTIVE || scope === CheckoutScope.MINE,
    status: scope === CheckoutScope.MINE_ACTIVE || scope === CheckoutScope.ALL_ACTIVE ? CheckoutStatus.ACTIVE : undefined,
  });
  const { mutateAsync: checkin } = useCheckin();

  const scopes = [
    ...(canUse
      ? [
          { value: CheckoutScope.MINE_ACTIVE, label: 'My active' },
          { value: CheckoutScope.MINE, label: 'My history' },
        ]
      : []),
    ...(canSeeAll
      ? [
          { value: CheckoutScope.ALL_ACTIVE, label: 'All active' },
          { value: CheckoutScope.ALL, label: 'All' },
        ]
      : []),
  ];
  const checkingInMine = checkingIn?.user?.id === user?.id;

  return (
    <PageShell kpis={<CheckoutKpis />}
      title="In use now"
      description="Credentials people hold at the moment. Show the password of yours, or give it back when you are done."
      actions={
        <Segmented
          options={scopes}
          value={scope}
          onChange={(v) => {
            setScope(v as CheckoutScope);
            setPage(1);
          }}
        />
      }
    >
      <CheckoutsTable
        query={checkouts}
        pagination={paginationFor(checkouts.data?.total)}
        currentUserId={user?.id}
        canRevoke={canRevoke}
        onReveal={setRevealing}
        onCheckin={setCheckingIn}
      />
      <RevealModal checkout={revealing} onClose={() => setRevealing(null)} />
      <ConfirmModal
        open={checkingIn !== null}
        danger={!checkingInMine}
        title={checkingInMine ? 'Check this credential back in?' : 'End this person\'s access?'}
        confirmLabel={checkingInMine ? 'Give back' : 'Revoke'}
        onCancel={() => setCheckingIn(null)}
        onConfirm={async () => {
          if (!checkingIn) return;
          try {
            await checkin(checkingIn.id);
            notify.success('Given back');
            setCheckingIn(null);
          } catch {
            // apiClient's interceptor already toasted the failure.
          }
        }}
      />
    </PageShell>
  );
}
