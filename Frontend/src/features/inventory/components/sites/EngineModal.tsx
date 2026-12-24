import { Alert, Input, Modal } from 'antd';
import { useState } from 'react';
import { Box, Button, FormField, ModalFooter, ModalTitle, StatusTag, Text } from '@/components';
import { StatusVariant } from '@/constants/enums/status';
import { useChangeSites, useEngineSetup, useSites } from '@/features/inventory/hooks';
import type { Site, SiteEngine } from '@/services/inventory-services';
import { Commands } from './Commands';
import { MAKE_KEY, startEngine } from './engineSetup';

function Start({ site, engine }: { site: Site; engine: SiteEngine }) {
  const setup = useEngineSetup(site.id, engine.id);
  const sites = useSites({ live: true });
  const online = sites.data?.find((s) => s.id === site.id)?.engines.find((e) => e.id === engine.id)?.online;
  return (
    <>
      <Text variant="caption" className="mb-2">
        Run this on {engine.name}. It keeps one outgoing SSH connection to PAMX open; no port has to be opened towards
        the site.
      </Text>
      {setup.data && !setup.data.known_host && (
        <Alert className="!mb-3" type="warning" showIcon title="The gateway has not told its key yet. Open this again in a minute." />
      )}
      {setup.data?.known_host && <Commands text={startEngine(setup.data)} />}
      <StatusTag
        label={online ? 'connected' : 'waiting for it to connect'}
        variant={online ? StatusVariant.SUCCESS : StatusVariant.WARNING}
      />
    </>
  );
}

/** Set up an engine: its key first, then what starts it. With `engine`, only the second part. */
export function EngineModal({ site, engine, onClose }: { site: Site; engine: SiteEngine | null; onClose: () => void }) {
  const { addEngine } = useChangeSites();
  const [name, setName] = useState('');
  const [publicKey, setPublicKey] = useState('');
  const [added, setAdded] = useState<SiteEngine | null>(engine);

  const register = async () => {
    try {
      const known = new Set(site.engines.map((e) => e.id));
      const { data } = await addEngine.mutateAsync({ id: site.id, name: name.trim(), public_key: publicKey });
      setAdded(data.engines.find((e) => !known.has(e.id)) ?? null);
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal
      open
      width={680}
      title={<ModalTitle>{added ? `Start ${added.name}` : `New engine for ${site.name}`}</ModalTitle>}
      onCancel={onClose}
      footer={null}
    >
      <Box className="border-0 px-2">
        {added ? (
          <Start site={site} engine={added} />
        ) : (
          <>
            <Text variant="caption" className="mb-2">
              An engine is any Linux machine in the site that can reach its systems and PAMX. Make its key there:
            </Text>
            <Commands text={MAKE_KEY} />
            <FormField label="Name of the machine" htmlFor="engine-name" required>
              <Input id="engine-name" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
            </FormField>
            <FormField
              label="Its public key"
              htmlFor="engine-key"
              required
              hint="The last line the commands printed. The private key stays on the machine."
            >
              <Input.TextArea
                id="engine-key"
                rows={3}
                className="font-mono"
                placeholder="ssh-ed25519 AAAA..."
                value={publicKey}
                onChange={(e) => setPublicKey(e.target.value)}
              />
            </FormField>
          </>
        )}
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            {added ? 'Close' : 'Cancel'}
          </Button>
          {!added && (
            <Button
              variant="primary"
              size="small"
              disabled={!name.trim() || !publicKey.trim()}
              loading={addEngine.isPending}
              onClick={() => void register()}
            >
              Register
            </Button>
          )}
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default EngineModal;
