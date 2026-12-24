import { CloudServerOutlined, KeyOutlined, SearchOutlined } from '@ant-design/icons';
import { AutoComplete, Input } from 'antd';
import { useMemo, useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { ROUTES, searchPath } from '@/constants/enums/routes';
import { getAccessibleSections } from '@/constants/menuConfig';
import { routeAccessOf } from '@/constants/routeAccess';
import { useAuth } from '@/context/AuthContext';

const MAX_PAGES = 6;

const Row = ({ icon, title, note }: { icon: ReactNode; title: string; note: string }) => (
  <div className="flex items-start gap-3 py-0.5">
    <span className="mt-0.5 text-(--link)">{icon}</span>
    <span className="min-w-0">
      <span className="block truncate">{title}</span>
      <span className="block truncate text-xs text-(--muted-foreground)">{note}</span>
    </span>
  </div>
);

/** One box to find a credential, an asset, or the page where something is done. */
export function GlobalSearch({ size, className }: { size?: 'large'; className?: string }) {
  const { canAccess } = useAuth();
  const navigate = useNavigate();
  const [text, setText] = useState('');
  const term = text.trim();
  const pages = useMemo(() => getAccessibleSections(canAccess).flatMap((s) => s.items), [canAccess]);

  const options = useMemo(() => {
    if (!term) return [];
    const wanted = term.toLowerCase();
    const found = pages.filter((p) => `${p.label} ${p.hint}`.toLowerCase().includes(wanted)).slice(0, MAX_PAGES);
    const lists = [
      { route: ROUTES.ACCOUNTS, icon: <KeyOutlined />, title: 'Credentials', note: 'By user name, asset or address' },
      { route: ROUTES.TARGETS, icon: <CloudServerOutlined />, title: 'Assets', note: 'By name or address' },
    ].filter((l) => canAccess(routeAccessOf(l.route)));
    return [
      ...lists.map((l) => ({
        value: searchPath(l.route, term),
        label: <Row icon={l.icon} title={`“${term}” in ${l.title}`} note={l.note} />,
      })),
      ...found.map((p) => ({ value: p.key, label: <Row icon={p.icon} title={p.label} note={p.hint} /> })),
    ];
  }, [term, pages, canAccess]);

  return (
    <AutoComplete
      className={className}
      value={text}
      options={options}
      defaultActiveFirstOption
      popupMatchSelectWidth={360}
      onSearch={setText}
      onSelect={(to: string) => {
        setText('');
        navigate(to);
      }}
    >
      <Input
        size={size}
        allowClear
        prefix={<SearchOutlined />}
        placeholder={size ? 'What are you looking for? A server, a user name, a page…' : 'Search'}
        aria-label="Search credentials, assets and pages"
      />
    </AutoComplete>
  );
}

export default GlobalSearch;
