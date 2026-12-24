import { HomeOutlined } from '@ant-design/icons';
import { useMemo } from 'react';
import { Link, matchPath, useLocation, useSearchParams } from 'react-router-dom';
import { ROUTES, vaultFolderPath } from '@/constants/enums/routes';
import { Shelf, SHELF_LABEL, VaultParam } from '@/constants/enums/vault';
import { getAccessibleSections, landingRoute, locate, VAULT_SECTION } from '@/constants/menuConfig';
import { useAuth } from '@/context/AuthContext';
import { useAccount } from '@/features/inventory/hooks';
import { folderLabel, folderTrail } from '@/features/safes/folderTree';
import { useFolders } from '@/features/safes/hooks';

interface Step {
  key: string;
  label: string;
  to: string;
}

const isShelf = (value: string | null): value is Shelf => Object.values(Shelf).some((s) => s === value);

/** Inside the vault: Vault, then the shelf or each folder down to this one, then the account. */
function VaultTrail() {
  const { pathname } = useLocation();
  const [params] = useSearchParams();
  const accountId = matchPath(ROUTES.ACCOUNT_DETAIL, pathname)?.params.accountId ?? '';
  const account = useAccount(accountId).data;
  const folders = useFolders();
  const shelf = params.get(VaultParam.SHELF);
  const folderId = accountId ? account?.safe.id : params.get(VaultParam.FOLDER);

  const steps: Step[] = [
    { key: 'vault', label: 'Vault', to: ROUTES.ACCOUNTS },
    ...folderTrail(folders.data, folderId).map((f) => ({ key: f.id, label: folderLabel(f), to: vaultFolderPath(f.id) })),
  ];
  if (!accountId && isShelf(shelf)) steps.push({ key: shelf, label: SHELF_LABEL[shelf], to: pathname });
  if (accountId) steps.push({ key: accountId, label: account?.username ?? 'Account', to: pathname });
  return <Steps steps={steps} />;
}

/** Connected arrows: every step above this screen is a link, and this screen is amber. */
function Steps({ steps }: { steps: Step[] }) {
  const { canAccess } = useAuth();
  const { pathname } = useLocation();
  const home = landingRoute(canAccess);
  return (
    <nav aria-label="You are here" className="mb-4">
      <ol className="wx-trail">
        {pathname !== home && (
          <li>
            <Link to={home} className="wx-trail-step" aria-label="Home">
              <HomeOutlined />
            </Link>
          </li>
        )}
        {steps.map((s, i) => (
          <li key={s.key}>
            {i === steps.length - 1 ? (
              <span aria-current="page" title={s.label} className="wx-trail-step wx-trail-here">
                <span className="truncate">{s.label}</span>
              </span>
            ) : (
              <Link to={s.to} title={s.label} className="wx-trail-step">
                <span className="truncate">{s.label}</span>
              </Link>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}

/** Where this screen sits, above every page. */
export function LocationTrail() {
  const { canAccess } = useAuth();
  const { pathname } = useLocation();
  const sections = useMemo(() => getAccessibleSections(canAccess), [canAccess]);
  const { section, item } = locate(sections, pathname);

  if (section?.key === VAULT_SECTION) return <VaultTrail />;
  if (!section || !item) {
    return <Steps steps={[{ key: 'own', label: pathname === ROUTES.SECURITY ? 'Your security' : 'PAMX', to: pathname }]} />;
  }
  const steps: Step[] = [{ key: item.key, label: item.label, to: item.key }];
  if (section.items.length > 1) steps.unshift({ key: section.key, label: section.label, to: section.items[0]?.key ?? item.key });
  return <Steps steps={steps} />;
}

export default LocationTrail;
