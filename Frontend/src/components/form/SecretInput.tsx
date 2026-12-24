import { Input } from 'antd';
import type { ClipboardEvent } from 'react';

interface Props {
  id: string;
  value: string;
  onChange: (value: string) => void;
  /** An SSH key: several lines from the start. */
  multiline?: boolean;
}

/** A password, or a secret of several lines such as a private key: a password field would drop
 * its line breaks without a word, so it turns into a text field when one is pasted. */
export function SecretInput({ id, value, onChange, multiline = false }: Props) {
  if (multiline || value.includes('\n')) {
    return (
      <Input.TextArea
        id={id}
        rows={6}
        className="!font-mono !text-xs"
        autoComplete="off"
        spellCheck={false}
        placeholder={multiline ? '-----BEGIN OPENSSH PRIVATE KEY-----' : undefined}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    );
  }
  const onPaste = (e: ClipboardEvent<HTMLInputElement>) => {
    const text = e.clipboardData.getData('text');
    if (!text.trim().includes('\n')) return;
    e.preventDefault();
    onChange(text);
  };
  return (
    <Input.Password id={id} autoComplete="new-password" value={value} onPaste={onPaste} onChange={(e) => onChange(e.target.value)} />
  );
}

export default SecretInput;
