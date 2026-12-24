import { DeleteOutlined, PlusOutlined } from '@ant-design/icons';
import { Empty, Skeleton, Tooltip, Typography } from 'antd';
import { useState } from 'react';
import { Button, ConfirmModal, ErrorState, PageShell, SectionCard, StatusTag, Text } from '@/components';
import { StatusVariant } from '@/constants/enums/status';
import { EngineModal, SiteFormModal } from '@/features/inventory/components';
import { useChangeSites, useSites } from '@/features/inventory/hooks';
import type { Site, SiteEngine } from '@/services/inventory-services';
import { fmtTime, fromNow } from '@/utils/format';

const stateOf = (s: Site) => {
  if (!s.is_active) return { label: 'switched off', variant: StatusVariant.NEUTRAL };
  if (s.online) return { label: 'online', variant: StatusVariant.SUCCESS };
  return s.engines.length
    ? { label: 'offline', variant: StatusVariant.DANGER }
    : { label: 'no engine yet', variant: StatusVariant.WARNING };
};

type Removing = { site: Site; engine: SiteEngine | null };

/** Networks PAMX is not on, and the engines that lead there. */
export default function Sites() {
  const query = useSites({ live: true });
  const { remove, removeEngine } = useChangeSites();
  const [form, setForm] = useState<{ site: Site | null } | null>(null);
  const [engine, setEngine] = useState<{ site: Site; engine: SiteEngine | null } | null>(null);
  const [removing, setRemoving] = useState<Removing | null>(null);

  const confirmRemove = async () => {
    if (!removing) return;
    try {
      if (removing.engine) await removeEngine.mutateAsync({ id: removing.site.id, engineId: removing.engine.id });
      else await remove.mutateAsync(removing.site.id);
      setRemoving(null);
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <PageShell
      title="Remote networks"
      description="Branch offices, clouds and other networks PAMX cannot reach by itself. An engine in each leads the way."
      actions={
        <Button variant="primary" icon={<PlusOutlined />} onClick={() => setForm({ site: null })}>
          New remote network
        </Button>
      }
    >
      {query.isError && <ErrorState error={query.error} onRetry={() => void query.refetch()} />}
      {query.isLoading && <Skeleton active />}
      {query.data?.length === 0 && (
        <Empty description="None yet. PAMX reaches every asset directly." image={Empty.PRESENTED_IMAGE_SIMPLE} />
      )}
      <div className="grid gap-4 xl:grid-cols-2">
        {query.data?.map((site) => (
          <SectionCard
            key={site.id}
            title={
              <span className="flex items-center gap-2">
                {site.name} <StatusTag {...stateOf(site)} />
              </span>
            }
            extra={
              <span className="flex gap-1">
                <Button variant="admin" size="small" onClick={() => setForm({ site })}>
                  Edit
                </Button>
                <Button variant="admin" size="small" onClick={() => setRemoving({ site, engine: null })}>
                  Delete
                </Button>
              </span>
            }
          >
            <Text variant="caption" className="mb-3">
              {site.target_count} {site.target_count === 1 ? 'target' : 'targets'}
              {site.description ? ` · ${site.description}` : ''}
            </Text>
            {site.engines.map((e) => (
              <div key={e.id} className="flex items-center justify-between gap-3 py-2">
                <div>
                  <Typography.Text strong>{e.name}</Typography.Text>
                  <Typography.Text type="secondary" className="block text-xs">
                    {e.online && e.connected_at ? (
                      <Tooltip title={fmtTime(e.connected_at)}>
                        connected {fromNow(e.connected_at)} from {e.remote_address}
                      </Tooltip>
                    ) : e.last_seen_at ? (
                      `last seen ${fromNow(e.last_seen_at)}`
                    ) : (
                      'never connected'
                    )}
                  </Typography.Text>
                </div>
                <span className="flex items-center gap-1">
                  <StatusTag
                    label={e.online ? 'online' : 'offline'}
                    variant={e.online ? StatusVariant.SUCCESS : StatusVariant.NEUTRAL}
                  />
                  <Button variant="admin" size="small" onClick={() => setEngine({ site, engine: e })}>
                    Setup
                  </Button>
                  <Button
                    variant="admin"
                    size="small"
                    aria-label={`Remove ${e.name}`}
                    icon={<DeleteOutlined />}
                    onClick={() => setRemoving({ site, engine: e })}
                  />
                </span>
              </div>
            ))}
            <Button variant="admin" size="small" icon={<PlusOutlined />} onClick={() => setEngine({ site, engine: null })}>
              Add engine
            </Button>
          </SectionCard>
        ))}
      </div>
      {form && <SiteFormModal site={form.site} onClose={() => setForm(null)} />}
      {engine && <EngineModal site={engine.site} engine={engine.engine} onClose={() => setEngine(null)} />}
      <ConfirmModal
        open={removing !== null}
        danger
        title={
          removing?.engine
            ? `Remove the engine ${removing.engine.name}? Its connection ends within seconds.`
            : `Delete the remote network ${removing?.site.name ?? ''}?`
        }
        confirmLabel={removing?.engine ? 'Remove' : 'Delete'}
        onCancel={() => setRemoving(null)}
        onConfirm={confirmRemove}
      />
    </PageShell>
  );
}
