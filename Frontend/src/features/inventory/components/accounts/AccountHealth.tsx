import { Space } from 'antd';
import { StatusTag } from '@/components';
import { StatusVariant } from '@/constants/enums/status';
import { SYNC_LABEL, SYNC_VARIANT } from '@/features/rotation/constants';
import type { Account } from '@/services/inventory-services';

/** Whether the stored secret still works, and what is happening to it. */
export function AccountHealth({ account: a }: { account: Account }) {
  return (
    <Space size={4} wrap>
      {!a.has_secret && <StatusTag label="nothing stored" variant={StatusVariant.WARNING} />}
      {a.risk_flags?.includes('high_risk_empty_password') && (
        <StatusTag label="empty password" variant={StatusVariant.DANGER} />
      )}
      {a.extra_lock && <StatusTag label="extra lock" variant={StatusVariant.INFO} />}
      {a.has_secret && !a.personal && !a.extra_lock && (
        <StatusTag
          label={SYNC_LABEL[a.sync_status] ?? a.sync_status}
          variant={SYNC_VARIANT[a.sync_status] ?? StatusVariant.NEUTRAL}
        />
      )}
      {a.rotation_status && a.rotation_status !== 'idle' && (
        <StatusTag label={a.rotation_status.replace(/_/g, ' ')} variant={StatusVariant.WARNING} />
      )}
    </Space>
  );
}

export default AccountHealth;
