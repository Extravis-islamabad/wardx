import { PlusOutlined } from '@ant-design/icons';
import { Input } from 'antd';
import { useState } from 'react';
import { Button, PageShell } from '@/components';
import { PERMISSIONS } from '@/constants/enums/permissions';
import { useAuth } from '@/context/AuthContext';
import { usePagination } from '@/hooks';
import { MoveFolderModal, SafeFormModal, SafeMembersDrawer, SafesTable } from '@/features/safes/components';
import { useSafes } from '@/features/safes/hooks';
import type { Safe } from '@/services/safes-services';
import SafeKpis from '@/features/safes/components/SafeKpis';

export default function Safes() {
  const { canAccess } = useAuth();
  const canManage = canAccess({ permission: PERMISSIONS.SAFES_MANAGE });
  const [search, setSearch] = useState('');
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<Safe | null>(null);
  const [viewing, setViewing] = useState<Safe | null>(null);
  const [moving, setMoving] = useState<Safe | null>(null);
  const { page, page_size, setPage, paginationFor } = usePagination();
  const safes = useSafes({ page, page_size, search: search || undefined });

  return (
    <PageShell kpis={<SafeKpis />}
      title="Folders and access"
      description="Every credential lives in one folder. The members of the folder decide who may see, use or manage it."
      actions={
        <>
          <Input.Search
            allowClear
            placeholder="Folder name"
            onSearch={(v) => {
              setSearch(v);
              setPage(1);
            }}
          />
          {canManage && (
            <Button
              variant="primary"
              icon={<PlusOutlined />}
              onClick={() => {
                setEditing(null);
                setFormOpen(true);
              }}
            >
              New folder
            </Button>
          )}
        </>
      }
    >
      <SafesTable
        query={safes}
        pagination={paginationFor(safes.data?.total)}
        canManage={canManage}
        onEdit={(s) => {
          setEditing(s);
          setFormOpen(true);
        }}
        onMembers={setViewing}
        onMove={setMoving}
      />
      {canManage && (
        <SafeFormModal
          open={formOpen}
          safe={editing}
          onClose={() => {
            setFormOpen(false);
            setEditing(null);
          }}
        />
      )}
      <MoveFolderModal folder={moving} onClose={() => setMoving(null)} />
      <SafeMembersDrawer safe={viewing} onClose={() => setViewing(null)} />
    </PageShell>
  );
}
