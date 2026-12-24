import { LockOutlined, LogoutOutlined } from '@ant-design/icons';
import { Dropdown } from 'antd';
import { useNavigate } from 'react-router-dom';
import { ROUTES } from '@/constants/enums/routes';
import { useAuth } from '@/context/AuthContext';

enum UserMenuKey {
  WHO = 'who',
  SECURITY = 'security',
  LOGOUT = 'logout',
}

const initials = (name: string): string =>
  name
    .split(/[\s._-]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w.charAt(0).toUpperCase())
    .join('');

/** Who is signed in, their own security page, and signing out. */
export function AccountMenu() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const name = user?.full_name || user?.username || '';
  return (
    <Dropdown
      trigger={['click']}
      placement="bottomRight"
      menu={{
        items: [
          {
            key: UserMenuKey.WHO,
            type: 'group',
            label: (
              <>
                <div className="font-semibold text-(--foreground)">{name}</div>
                <div className="text-xs capitalize">{user?.custom_role_name ?? user?.role}</div>
                {user?.company_code !== 'default' && user?.company_name && <div className="text-xs">{user.company_name}</div>}
              </>
            ),
          },
          { type: 'divider' },
          { key: UserMenuKey.SECURITY, icon: <LockOutlined />, label: 'My security and apps' },
          { key: UserMenuKey.LOGOUT, icon: <LogoutOutlined />, label: 'Sign out everywhere' },
        ],
        onClick: ({ key }) => (key === UserMenuKey.LOGOUT ? void logout() : navigate(ROUTES.SECURITY)),
      }}
    >
      <button
        type="button"
        aria-label={`Your account: ${name}`}
        className="flex h-9 w-9 shrink-0 cursor-pointer items-center justify-center rounded-xl border border-solid border-(--pill-border) bg-(--pill-bg) p-0 text-[13px] font-bold text-(--pill-text)"
      >
        {initials(name)}
      </button>
    </Dropdown>
  );
}

export default AccountMenu;
