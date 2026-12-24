import { ArrowRightOutlined, CheckOutlined } from '@ant-design/icons';
import { Link } from 'react-router-dom';
import { SectionCard } from '@/components';
import { PERMISSIONS } from '@/constants/enums/permissions';
import { ROUTES } from '@/constants/enums/routes';
import { routeAccessOf } from '@/constants/routeAccess';
import { useAuth } from '@/context/AuthContext';
import { useUsers } from '@/features/identity/hooks';
import type { DashboardSummary } from '@/services/dashboard-services';

interface Step {
  title: string;
  note: string;
  to: string;
  done?: boolean;
}

/** While PAMX is being set up: the steps in order. Afterwards: what people mostly come for. */
export function NextSteps({ data, loading }: { data?: DashboardSummary; loading: boolean }) {
  const { canAccess } = useAuth();
  const setsUp = canAccess({ permission: PERMISSIONS.TARGETS_MANAGE });
  const managesUsers = canAccess({ permission: PERMISSIONS.USERS_MANAGE });
  const users = useUsers({ page: 1, page_size: 1 }, { enabled: setsUp && managesUsers });

  const setup: Step[] = [
    { title: 'Add your assets', note: 'Servers, network devices, databases', to: ROUTES.TARGETS, done: !!data?.targets },
    { title: 'Add their credentials', note: 'The user names people sign in with', to: ROUTES.ACCOUNTS, done: !!data?.accounts },
    {
      title: 'Store the passwords',
      note: data?.accounts_without_secret ? `${data.accounts_without_secret} still without one` : 'PAMX keeps them encrypted',
      to: ROUTES.ACCOUNTS,
      done: !!data && data.accounts > data.accounts_without_secret,
    },
    ...(managesUsers
      ? [{ title: 'Add your users', note: 'Then give them access to a folder', to: ROUTES.USERS, done: (users.data?.total ?? 0) > 1 }]
      : []),
  ];
  const settingUp = setsUp && !!data && (!managesUsers || !!users.data) && setup.some((s) => !s.done);
  const next = setup.findIndex((s) => !s.done);

  const daily: Step[] = [
    { title: 'Open a server or web site', note: 'Pick a credential, then Connect', to: ROUTES.ACCOUNTS },
    { title: 'Show or give back a password', note: `${data?.my_active_checkouts ?? 0} in your hands`, to: ROUTES.CHECKOUTS },
    { title: 'Look at access requests', note: `${data?.pending_requests ?? 0} waiting for a decision`, to: ROUTES.REQUESTS },
    { title: 'Watch or replay a session', note: 'Live and recorded', to: ROUTES.SESSIONS },
  ].filter((s) => canAccess(routeAccessOf(s.to)));

  return (
    <SectionCard title={settingUp ? 'Set up PAMX' : 'What do you want to do?'} loading={loading} className="wx-surface h-full">
      <ol className="m-0 flex list-none flex-col gap-1.5 p-0">
        {(settingUp ? setup : daily).map((s, i) => (
          <li key={s.title}>
            <Link
              to={s.to}
              className={`wx-step group flex items-center gap-3 rounded-xl border border-solid px-3 py-2.5 ${
                settingUp && i === next ? 'border-(--pill-border) bg-(--pill-bg)' : 'border-transparent hover:bg-(--muted)'
              }`}
            >
              {settingUp && (
                <span
                  className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-solid text-xs font-semibold ${
                    s.done ? 'border-(--success-text) text-(--success-text)' : 'border-(--pill-border) text-(--pill-text)'
                  }`}
                >
                  {s.done ? <CheckOutlined aria-label="Done" /> : i + 1}
                </span>
              )}
              <span className="min-w-0 flex-1">
                <span className={`block text-[13px] font-medium ${s.done ? 'text-(--muted-foreground)' : 'text-(--foreground)'}`}>
                  {s.title}
                </span>
                <span className="block text-xs text-(--muted-foreground)">{s.note}</span>
              </span>
              <ArrowRightOutlined className="text-xs text-(--muted-foreground) group-hover:text-(--foreground)" />
            </Link>
          </li>
        ))}
      </ol>
    </SectionCard>
  );
}

export default NextSteps;
