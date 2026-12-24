import { CopyOutlined } from '@ant-design/icons';
import { Button } from '@/components';
import { notify } from '@/utils/notify';

/** Commands to paste into a terminal, as they are. */
export function Commands({ text }: { text: string }) {
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      notify.success('Copied');
    } catch {
      notify.error('The browser did not allow copying. Select the text instead.');
    }
  };
  return (
    <div className="mb-3">
      <pre className="m-0 max-h-56 overflow-auto rounded bg-black/80 p-3 font-mono text-xs text-white">{text}</pre>
      <div className="mt-1 text-right">
        <Button variant="admin" size="small" icon={<CopyOutlined />} onClick={() => void copy()}>
          Copy
        </Button>
      </div>
    </div>
  );
}

export default Commands;
