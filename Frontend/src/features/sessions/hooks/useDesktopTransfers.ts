import { useCallback, useRef, useState } from 'react';
import { Transfer } from '@/constants/enums/sessions';
import { attachTransfers, type DesktopTransfers, type FileJob } from '@/features/sessions/desktopTransfers';
import type { GuacClient } from '@/lib/guacamole';
import type { DesktopTicket } from '@/services/sessions-services';
import { notify } from '@/utils/notify';

const MB = 1_000_000;

/** What crosses between the open desktop and this computer, for the page around it. */
export function useDesktopTransfers() {
  const live = useRef<DesktopTransfers | null>(null);
  const maxBytes = useRef(0);
  const [allowed, setAllowed] = useState<ReadonlySet<Transfer>>(new Set());
  const [remoteText, setRemoteText] = useState('');
  const [driveReady, setDriveReady] = useState(false);
  const [jobs, setJobs] = useState<FileJob[]>([]);

  const attach = useCallback((guac: GuacClient, screen: HTMLElement, ticket: DesktopTicket) => {
    const may = new Set(ticket.transfers);
    maxBytes.current = ticket.file_max_bytes;
    setAllowed(may);
    setRemoteText('');
    setDriveReady(false);
    setJobs([]);
    const attached = attachTransfers(guac, screen, may, {
      onRemoteText: (text, copied) => {
        setRemoteText(text);
        if (!copied && text) notify.info('Text copied in the desktop. Open Transfer to take it.');
      },
      onDriveReady: () => setDriveReady(true),
      onJob: (job) => {
        setJobs((all) => [job, ...all.filter((j) => j.id !== job.id)].sort((a, b) => b.id - a.id));
        if (job.state === 'failed') notify.error(`${job.name} did not get through.`);
      },
    });
    live.current = attached;
    return () => {
      attached.cleanUp();
      if (live.current === attached) live.current = null;
    };
  }, []);

  const upload = useCallback((files: Iterable<File>) => {
    for (const file of files) {
      if (file.size > maxBytes.current) {
        notify.error(`${file.name} is too large: the limit is ${Math.floor(maxBytes.current / MB)} MB.`);
      } else {
        live.current?.upload(file);
      }
    }
  }, []);

  return { attach, live, allowed, remoteText, driveReady, jobs, upload };
}

export type DesktopTransferState = ReturnType<typeof useDesktopTransfers>;
