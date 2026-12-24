import { CopyOutlined, DownloadOutlined, EyeInvisibleOutlined, EyeOutlined } from '@ant-design/icons';
import { Button as AntdButton, Input, Space } from 'antd';
import { useState } from 'react';
import { checkoutsService, type RevealedSecret } from '@/services/access-services';
import { copyText } from '@/utils/copyText';
import { fmtBytes } from '@/utils/format';
import { notify } from '@/utils/notify';
import { saveBlob } from '@/utils/saveBlob';

const MASK_MAX_LENGTH = 24;

/** A revealed value: masked until asked for, with a copy button. */
export function SecretValue({ value, name = 'secret' }: { value: string; name?: string }) {
  const [visible, setVisible] = useState(false);
  const copy = async () => {
    if (await copyText(value)) notify.success('Copied — clear your clipboard when done');
    else notify.error('The browser did not allow copying. Select the text instead.');
  };
  const multiline = visible && value.includes('\n');
  const shown = visible ? value : '•'.repeat(Math.min(value.length, MASK_MAX_LENGTH));
  return (
    <Space.Compact block>
      {multiline ? (
        <Input.TextArea readOnly autoSize={{ maxRows: 8 }} value={shown} aria-label={name} className="font-mono" />
      ) : (
        <Input readOnly value={shown} aria-label={name} className="font-mono" />
      )}
      <AntdButton
        aria-label={`${visible ? 'Hide' : 'Show'} ${name}`}
        icon={visible ? <EyeInvisibleOutlined /> : <EyeOutlined />}
        onClick={() => setVisible((v) => !v)}
      />
      <AntdButton aria-label={`Copy ${name}`} icon={<CopyOutlined />} onClick={() => void copy()} />
    </Space.Compact>
  );
}

function SecretFiles({ secret }: { secret: RevealedSecret }) {
  const [busy, setBusy] = useState<string | null>(null);
  const save = async (file: RevealedSecret['files'][number]) => {
    setBusy(file.id);
    try {
      saveBlob(await checkoutsService.file(secret.checkout_id, file.id), file.name);
    } catch {
      // apiClient's interceptor already toasted the failure.
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="mt-3">
      <div className="mb-1 text-xs font-semibold">Files</div>
      <Space wrap>
        {secret.files.map((f) => (
          <AntdButton key={f.id} size="small" icon={<DownloadOutlined />} loading={busy === f.id} onClick={() => void save(f)}>
            {f.name} ({fmtBytes(f.size)})
          </AntdButton>
        ))}
      </Space>
    </div>
  );
}

/** The account's secret, the secret fields of its template, and its files. */
export function SecretValues({ secret }: { secret: RevealedSecret }) {
  return (
    <>
      <SecretValue value={secret.value} />
      {secret.fields.map((f) => (
        <div key={f.key} className="mt-3">
          <div className="mb-1 text-xs font-semibold">{f.label}</div>
          <SecretValue value={f.value} name={f.label} />
        </div>
      ))}
      {secret.files.length > 0 && <SecretFiles secret={secret} />}
    </>
  );
}

export default SecretValue;
