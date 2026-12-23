import { Breadcrumb } from 'antd';
import { Link } from 'react-router-dom';
import { ROUTES, vaultFolderPath } from '@/constants/enums/routes';
import { folderTrail } from '@/features/safes/folderTree';
import { useFolders } from '@/features/safes/hooks';

/** The path to a folder; `leaf` names what is inside it (an account). */
export function FolderTrail({ folderId, leaf }: { folderId: string | null | undefined; leaf?: string }) {
  const folders = useFolders();
  const trail = folderTrail(folders.data, folderId);
  return (
    <Breadcrumb
      items={[
        { title: <Link to={ROUTES.ACCOUNTS}>Vault</Link> },
        ...trail.map((f, i) => ({
          title: !leaf && i === trail.length - 1 ? f.name : <Link to={vaultFolderPath(f.id)}>{f.name}</Link>,
        })),
        ...(leaf ? [{ title: leaf }] : []),
      ]}
    />
  );
}

export default FolderTrail;
