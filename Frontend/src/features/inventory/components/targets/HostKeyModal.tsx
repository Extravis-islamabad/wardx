import { Descriptions, Modal } from 'antd';
import { Box, Button, ModalFooter, ModalTitle } from '@/components';
import { Protocol, SCREEN_PROTOCOLS, certificateName, changesOverSsh, hasHostKey, usesTlsApi } from '@/constants/enums/inventory';
import {
  useAcceptTargetHostKey,
  useAcceptTargetTlsCert,
  useProbeTargetHostKey,
  useProbeTargetTlsCert,
} from '@/features/inventory/hooks';
import type { Target } from '@/services/inventory-services';
import { fmtTime } from '@/utils/format';
import { IdentityPinSection } from './IdentityPinSection';

interface HostKeyModalProps {
  target: Target | null;
  onClose: () => void;
}

/**
 * Pin (or re-pin) a target's identities, each in two steps: read what the device presents
 * (no credential is sent), then accept it only after comparing the fingerprint with the
 * device. SSH targets pin their host key, databases and domain controllers their TLS
 * certificate, MikroTik targets both. Rotation is refused until everything the target has is pinned.
 */
export function HostKeyModal({ target, onClose }: HostKeyModalProps) {
  const { mutateAsync: probeKey } = useProbeTargetHostKey();
  const { mutateAsync: acceptKey, isPending: acceptingKey } = useAcceptTargetHostKey();
  const { mutateAsync: probeCert } = useProbeTargetTlsCert();
  const { mutateAsync: acceptCert, isPending: acceptingCert } = useAcceptTargetTlsCert();
  const certificate = target && certificateName(target);
  const withKey = !!target && hasHostKey(target);
  const overSsh = !!target && changesOverSsh(target);
  const heading = overSsh ? 'Host key and certificate' : withKey ? 'Host key' : 'Certificate';

  return (
    <Modal
      open={target !== null}
      title={<ModalTitle>{target ? `${heading}: ${target.name}` : heading}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      width={certificate ? 720 : 560}
      destroyOnHidden
    >
      {target && (
        <Box className="px-2 border-0">
          {withKey && (
            <IdentityPinSection
              title="SSH host key"
              targetId={target.id}
              probe={probeKey}
              accept={acceptKey}
              accepting={acceptingKey}
              mismatchTitle="The device presented a host key other than the pinned one."
              details={(p) => <Descriptions.Item label="Key type">{p.key_type}</Descriptions.Item>}
              compareHint={
                overSsh ? (
                  <>
                    Only password changes need it. On the Windows host (OpenSSH Server installed and running), run{' '}
                    <code>ssh-keygen -lf C:\ProgramData\ssh\ssh_host_ed25519_key.pub</code> and check it is exactly
                    the one presented above.
                  </>
                ) : (
                <>
                  Compare it with the fingerprint read on the device itself or over a trusted path (not this network
                  path), e.g. <code>ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub</code> on Linux, and check it is
                  exactly the one presented above.
                </>
                )
              }
            />
          )}
          {certificate && (
            <IdentityPinSection
              title={certificate}
              targetId={target.id}
              probe={probeCert}
              accept={acceptCert}
              accepting={acceptingCert}
              mismatchTitle={`The device presented a different ${certificate} than the pinned one.`}
              details={(p) => (
                <>
                  <Descriptions.Item label="Subject">{p.subject}</Descriptions.Item>
                  <Descriptions.Item label="Valid until">{p.not_after ? fmtTime(p.not_after) : '—'}</Descriptions.Item>
                </>
              )}
              compareHint={
                usesTlsApi(target.platform) ? (
                  <>
                    On the device console, run{' '}
                    <code>/certificate print detail where name=&lt;api-ssl certificate&gt;</code> and check its{' '}
                    <code>fingerprint</code> is the one presented above (RouterOS prints it in lower case without
                    colons). Rotation is refused until both identities are pinned.
                  </>
                ) : (
                  <>
                    {target.protocol === Protocol.RDP ? (
                      <>
                        On the Windows host, open <code>certlm.msc</code> → Remote Desktop → Certificates, export the
                        certificate (as DER) and run <code>certutil -hashfile &lt;file.cer&gt; SHA256</code>. Windows
                        replaces its own certificate about every six months; accept the new one here when it does.
                      </>
                    ) : target.protocol === Protocol.HTTPS ? (
                      <>
                        On the site&apos;s own server or console, look up the SHA-256 fingerprint of its certificate. A
                        site whose certificate comes from a known authority needs no pin.
                      </>
                    ) : target.protocol === Protocol.LDAPS ? (
                      <>
                        On the domain controller, export its certificate from <code>certlm.msc</code> (Personal) and run{' '}
                        <code>certutil -hashfile &lt;file.cer&gt; SHA256</code> (exported as DER).
                      </>
                    ) : (
                      <>
                        On the database server, run{' '}
                        <code>openssl x509 -noout -fingerprint -sha256 -in &lt;certificate file&gt;</code>.
                      </>
                    )}{' '}
                    Check it is the fingerprint presented above.{' '}
                    {SCREEN_PROTOCOLS.includes(target.protocol)
                      ? 'The first session pins it by itself; a different one later is refused.'
                      : 'Rotation is refused until the certificate is pinned.'}
                  </>
                )
              }
            />
          )}
          <ModalFooter>
            <Button variant="admin" size="small" onClick={onClose}>
              Close
            </Button>
          </ModalFooter>
        </Box>
      )}
    </Modal>
  );
}
