import { CopyOutlined, EyeInvisibleOutlined, EyeOutlined } from '@ant-design/icons';
import { Alert, Button as AntdButton, Descriptions, Input, Modal, Space } from 'antd';
import { useEffect, useState } from 'react';
import { Box, Button, ModalFooter, ModalTitle } from '@/components';
import { useFullClientId } from '@/features/provider/useFullClientId';
import type { NewAppSecret } from '@/services/provider-services';
import { copyText } from '@/utils/copyText';
import { notify } from '@/utils/notify';

const MASK = '•'.repeat(24);
/** Sets up the command line of the SDK (sdk/README.md); it asks for the secret itself. */
const initCommand = (clientId: string) => `pamx init --url ${window.location.origin} --client-id ${clientId}`;

/** A new client secret, shown once: PAMX keeps only its hash and can never show it again. */
export function SecretOnceModal({ created, onClose }: { created: NewAppSecret | null; onClose: () => void }) {
  const fullClientId = useFullClientId();
  const [visible, setVisible] = useState(false);
  useEffect(() => setVisible(false), [created]);

  const copy = async (value: string, what: string) => {
    if (await copyText(value)) notify.success(`${what} copied — clear your clipboard when done`);
    else notify.error('The browser did not allow copying. Select the text instead.');
  };

  return (
    <Modal
      open={!!created}
      title={<ModalTitle>{`Client secret for ${created?.app.name ?? ''}`}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      mask={{ closable: false }}
      destroyOnHidden
      width={620}
    >
      <Box className="px-2 border-0">
        <Alert
          className="!mb-3"
          type="warning"
          showIcon
          title="Copy the client secret now. It is shown only once; PAMX stores only a hash of it."
          description="Put it in the program's secret store or environment, never in a database or a ticket."
        />
        {created && (
          <Descriptions column={1} size="small" className="!mb-3">
            <Descriptions.Item label="client_id">
              <Space.Compact block>
                <Input readOnly value={fullClientId(created.client_id)} className="font-mono" />
                <AntdButton
                  aria-label="Copy client id"
                  icon={<CopyOutlined />}
                  onClick={() => void copy(fullClientId(created.client_id), 'Client id')}
                />
              </Space.Compact>
            </Descriptions.Item>
            <Descriptions.Item label="client_secret">
              <Space.Compact block>
                <Input readOnly value={visible ? created.client_secret : MASK} className="font-mono" />
                <AntdButton
                  aria-label={visible ? 'Hide secret' : 'Show secret'}
                  icon={visible ? <EyeInvisibleOutlined /> : <EyeOutlined />}
                  onClick={() => setVisible((v) => !v)}
                />
                <AntdButton
                  aria-label="Copy client secret"
                  icon={<CopyOutlined />}
                  onClick={() => void copy(created.client_secret, 'Client secret')}
                />
              </Space.Compact>
            </Descriptions.Item>
            <Descriptions.Item label="pamx command">
              <Space.Compact block>
                <Input readOnly value={initCommand(fullClientId(created.client_id))} className="font-mono" />
                <AntdButton
                  aria-label="Copy command"
                  icon={<CopyOutlined />}
                  onClick={() => void copy(initCommand(fullClientId(created.client_id)), 'Command')}
                />
              </Space.Compact>
            </Descriptions.Item>
          </Descriptions>
        )}
        <ModalFooter>
          <Button variant="primary" size="small" onClick={onClose}>
            I have stored it
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default SecretOnceModal;
