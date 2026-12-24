import { Alert, Input, Modal } from 'antd';
import { useEffect, useState } from 'react';
import { Box, FormField, ModalTitle } from '@/components';
import { useLookUpTicket } from '@/features/ticket-systems/hooks';
import type { TicketLookup, TicketSystem } from '@/services/ticket-systems-services';

const about = (t: TicketLookup) =>
  [t.summary, t.state && `State: ${t.state}`, t.assignee ? `Assigned to ${t.assignee}` : 'Assigned to nobody']
    .filter(Boolean)
    .join(' · ');

/** Asks a ticket system about one ticket, to see that it is set up right. */
export function TicketLookupModal({ system, onClose }: { system: TicketSystem | null; onClose: () => void }) {
  const { mutate: lookUp, isPending, data, reset } = useLookUpTicket();
  const [ticket, setTicket] = useState('');

  useEffect(() => {
    setTicket('');
    reset();
  }, [system?.id, reset]);

  return (
    <Modal
      open={system !== null}
      title={<ModalTitle>Look up a ticket in {system?.name}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="border-0 px-2">
        <FormField label="Ticket number" htmlFor="lookup-ticket" hint="Any ticket that exists there. Nothing is changed.">
          <Input.Search
            id="lookup-ticket"
            value={ticket}
            maxLength={40}
            onChange={(e) => setTicket(e.target.value)}
            enterButton="Look up"
            loading={isPending}
            onSearch={(value) => system && value.trim() && lookUp({ id: system.id, ticket: value.trim() })}
          />
        </FormField>
        {data && (
          <Alert
            type={data.found && data.open ? 'success' : 'warning'}
            showIcon
            title={
              data.found
                ? `${data.number} is ${data.open ? 'open' : 'not open, so it gives no access'}`
                : 'The system answered, but has no such ticket'
            }
            description={data.found ? about(data) : undefined}
          />
        )}
      </Box>
    </Modal>
  );
}

export default TicketLookupModal;
