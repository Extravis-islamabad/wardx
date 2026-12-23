import { StarFilled, StarOutlined } from '@ant-design/icons';
import { Button } from 'antd';
import { useStarAccount } from '@/features/inventory/hooks';
import type { Account } from '@/services/inventory-services';

/** Stars an account for the signed-in user only. */
export function StarButton({ account }: { account: Account }) {
  const { mutate, isPending } = useStarAccount();
  const label = account.starred ? 'Remove star' : 'Star';
  return (
    <Button
      type="text"
      size="small"
      title={label}
      aria-label={`${label}: ${account.username} on ${account.target?.name}`}
      aria-pressed={account.starred}
      disabled={isPending}
      icon={account.starred ? <StarFilled className="text-(--warning)!" /> : <StarOutlined />}
      onClick={() => mutate({ id: account.id, starred: !account.starred })}
    />
  );
}

export default StarButton;
