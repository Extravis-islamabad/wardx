import { Link, matchPath, useLocation, useSearchParams } from 'react-router-dom';
import { ROUTES, vaultFolderPath } from '@/constants/enums/routes';
import { Shelf, SHELF_LABEL, VaultParam } from '@/constants/enums/vault';
import { useAccount } from '@/features/inventory/hooks';
import { folderLabel, folderTrail } from '@/features/safes/folderTree';
import { useFolders } from '@/features/safes/hooks';

interface Step {
  key: string;
  label: string;
  to: string;
}

const isShelf = (value: string | null): value is Shelf => Object.values(Shelf).some((s) => s === value);

/** Where this is in the vault: the shelf or each folder down to this one, then the credential. */
export function VaultTrail() {
  const { pathname } = useLocation();
  const [params] = useSearchParams();
  const accountId = matchPath(ROUTES.ACCOUNT_DETAIL, pathname)?.params.accountId ?? '';
  const account = useAccount(accountId).data;
  const folders = useFolders();
  const shelf = params.get(VaultParam.SHELF);
  const folderId = accountId ? account?.safe.id : params.get(VaultParam.FOLDER);

  const steps: Step[] = [
    { key: 'vault', label: 'Credentials', to: ROUTES.ACCOUNTS },
    ...folderTrail(folders.data, folderId).map((f) => ({ key: f.id, label: folderLabel(f), to: vaultFolderPath(f.id) })),
  ];
  if (!accountId && isShelf(shelf)) steps.push({ key: shelf, label: SHELF_LABEL[shelf], to: pathname });
  if (accountId) steps.push({ key: accountId, label: account?.username ?? 'Credential', to: pathname });

  return (
    <nav aria-label="You are here">
      <ol className="wx-trail">
        {steps.map((s, i) => (
          <li key={s.key}>
            {i === steps.length - 1 ? (
              <span aria-current="page" title={s.label} className="wx-trail-step wx-trail-here">
                {s.label}
              </span>
            ) : (
              <Link to={s.to} title={s.label} className="wx-trail-step">
                {s.label}
              </Link>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}

export default VaultTrail;
