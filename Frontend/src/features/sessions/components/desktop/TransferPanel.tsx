import {
  ArrowUpOutlined,
  CopyOutlined,
  DownloadOutlined,
  FileOutlined,
  FolderFilled,
  ReloadOutlined,
  UploadOutlined,
} from '@ant-design/icons';
import { Drawer, Empty, Input, Progress, Typography } from 'antd';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Button } from '@/components';
import { Transfer } from '@/constants/enums/sessions';
import { DRIVE_ROOT, type DriveEntry, type FileJob } from '@/features/sessions/desktopTransfers';
import type { DesktopTransferState } from '@/features/sessions/hooks';
import { copyText } from '@/utils/copyText';
import { notify } from '@/utils/notify';

const PANEL_SIZE = 380;
const JOB_STATUS = { going: 'active', done: 'success', failed: 'exception' } as const;

interface TransferPanelProps {
  open: boolean;
  onClose: () => void;
  transfers: DesktopTransferState;
}

/** Texts and files between the desktop and this computer. Shows only what the folder allows. */
export function TransferPanel({ open, onClose, transfers }: TransferPanelProps) {
  const { allowed } = transfers;
  const files = allowed.has(Transfer.UPLOAD) || allowed.has(Transfer.DOWNLOAD);
  return (
    <Drawer open={open} onClose={onClose} size={PANEL_SIZE} title="Transfer" mask={false} getContainer={false}>
      <Typography.Paragraph type="secondary" className="text-xs">
        Every text and file is written to the audit trail with its size, and files with their name. Contents are not
        kept.
      </Typography.Paragraph>
      {allowed.has(Transfer.PASTE) && <TextIn transfers={transfers} />}
      {allowed.has(Transfer.COPY) && <TextOut text={transfers.remoteText} />}
      {files && <Drive active={open} transfers={transfers} />}
    </Drawer>
  );
}

function TextIn({ transfers }: { transfers: DesktopTransferState }) {
  const [text, setText] = useState('');
  return (
    <section className="mb-5">
      <h3 className="mb-1 text-sm font-semibold">Text to the desktop</h3>
      <Typography.Text type="secondary" className="text-xs">
        Ctrl + V in the desktop pastes from this computer. This box works too, without the keyboard.
      </Typography.Text>
      <Input.TextArea
        className="mt-2"
        aria-label="Text to the desktop"
        autoSize={{ minRows: 2, maxRows: 6 }}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <div className="mt-2 text-right">
        <Button
          variant="primary"
          size="small"
          disabled={!text}
          onClick={() => {
            transfers.live.current?.sendText(text);
            setText('');
            notify.success("On the desktop's clipboard: paste it there");
          }}
        >
          Put on its clipboard
        </Button>
      </div>
    </section>
  );
}

function TextOut({ text }: { text: string }) {
  return (
    <section className="mb-5">
      <h3 className="mb-1 text-sm font-semibold">Last copied in the desktop</h3>
      <Input.TextArea
        readOnly
        aria-label="Last copied in the desktop"
        placeholder="Nothing copied yet"
        autoSize={{ minRows: 2, maxRows: 6 }}
        value={text}
      />
      <div className="mt-2 text-right">
        <Button
          variant="admin"
          size="small"
          icon={<CopyOutlined />}
          disabled={!text}
          onClick={async () => {
            if (await copyText(text)) notify.success('Copied');
            else notify.error('The browser did not allow copying. Select the text instead.');
          }}
        >
          Copy
        </Button>
      </div>
    </section>
  );
}

function Drive({ active, transfers }: { active: boolean; transfers: DesktopTransferState }) {
  const { allowed, driveReady, jobs, upload, live } = transfers;
  const picker = useRef<HTMLInputElement>(null);
  const [path, setPath] = useState(DRIVE_ROOT);
  const [entries, setEntries] = useState<DriveEntry[]>([]);
  const [problem, setProblem] = useState('');
  const uploaded = jobs.filter((j) => j.upload && j.state === 'done').length;

  const load = useCallback(async () => {
    try {
      setEntries((await live.current?.list(path)) ?? []);
      setProblem('');
    } catch (e) {
      setProblem((e as Error).message);
    }
  }, [live, path]);

  useEffect(() => {
    if (active && driveReady) void load();
  }, [active, driveReady, load, uploaded]);

  return (
    <section>
      <h3 className="mb-1 text-sm font-semibold">Files</h3>
      <Typography.Text type="secondary" className="text-xs">
        The desktop shows these on the drive “Files on PAMX”. It is emptied when the session ends.
      </Typography.Text>
      <div className="my-2 flex items-center gap-2">
        {path !== DRIVE_ROOT && (
          <Button
            variant="admin"
            size="small"
            aria-label="Up one folder"
            icon={<ArrowUpOutlined />}
            onClick={() => setPath(path.slice(0, path.lastIndexOf('/')) || DRIVE_ROOT)}
          />
        )}
        <code className="mr-auto truncate text-xs">{path}</code>
        <Button
          variant="admin"
          size="small"
          aria-label="Refresh"
          icon={<ReloadOutlined />}
          disabled={!driveReady}
          onClick={() => void load()}
        />
        {allowed.has(Transfer.UPLOAD) && (
          <>
            <input
              ref={picker}
              type="file"
              multiple
              hidden
              onChange={(e) => {
                upload(Array.from(e.target.files ?? []));
                e.target.value = '';
              }}
            />
            <Button
              variant="primary"
              size="small"
              icon={<UploadOutlined />}
              disabled={!driveReady}
              onClick={() => picker.current?.click()}
            >
              Upload
            </Button>
          </>
        )}
      </div>
      {problem && <Typography.Text type="danger">{problem}</Typography.Text>}
      {!problem && !entries.length && (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={driveReady ? 'No files here' : 'Waiting for the desktop'} />
      )}
      <ul className="m-0 list-none p-0">
        {entries.map((entry) => (
          <li key={entry.path} className="flex items-center gap-2 border-b border-(--border) py-1.5">
            {entry.folder ? <FolderFilled className="text-(--primary)" /> : <FileOutlined />}
            {entry.folder ? (
              <button
                type="button"
                className="mr-auto cursor-pointer truncate border-0 bg-transparent p-0 text-left text-(--foreground) hover:underline"
                onClick={() => setPath(entry.path)}
              >
                {entry.name}
              </button>
            ) : (
              <span className="mr-auto truncate" title={entry.name}>
                {entry.name}
              </span>
            )}
            {!entry.folder && allowed.has(Transfer.DOWNLOAD) && (
              <Button
                variant="ghost"
                size="small"
                aria-label={`Download ${entry.name}`}
                icon={<DownloadOutlined />}
                onClick={() => live.current?.download(entry)}
              />
            )}
          </li>
        ))}
      </ul>
      {jobs.length > 0 && <Jobs jobs={jobs} />}
    </section>
  );
}

function Jobs({ jobs }: { jobs: FileJob[] }) {
  return (
    <div className="mt-4">
      {jobs.map((job) => (
        <div key={job.id} className="mb-1">
          <div className="truncate text-xs">
            {job.upload ? 'To the desktop' : 'To this computer'}: {job.name}
          </div>
          <Progress
            size="small"
            status={JOB_STATUS[job.state]}
            percent={job.state === 'done' ? 100 : (job.percent ?? 0)}
            showInfo={job.percent !== null || job.state !== 'going'}
          />
        </div>
      ))}
    </div>
  );
}

export default TransferPanel;
