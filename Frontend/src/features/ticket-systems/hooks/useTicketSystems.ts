import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ticketSystemsService, type TicketSystemPayload } from '@/services/ticket-systems-services';
import { ticketSystemsKeys } from './ticketSystemsKeys';

export function useTicketSystems() {
  return useQuery({
    queryKey: ticketSystemsKeys.all,
    queryFn: async () => (await ticketSystemsService.list()).data,
  });
}

/** Names only, for whoever sets a folder's approval policy. */
export function useTicketSystemOptions(enabled: boolean) {
  return useQuery({
    queryKey: ticketSystemsKeys.options,
    queryFn: async () => (await ticketSystemsService.options()).data,
    enabled,
  });
}

/** The form and field names BMC ships. */
export function useRemedyForms(enabled: boolean) {
  return useQuery({
    queryKey: ticketSystemsKeys.remedyForms,
    queryFn: async () => (await ticketSystemsService.remedyForms()).data,
    enabled,
    staleTime: Infinity,
  });
}

function useTicketSystemsChange<T, R>(mutationFn: (input: T) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn,
    // A failed look-up also changes what the list says about the system.
    onSettled: () => qc.invalidateQueries({ queryKey: ticketSystemsKeys.all }),
  });
}

export const useSaveTicketSystem = () =>
  useTicketSystemsChange(({ id, payload }: { id: string | null; payload: TicketSystemPayload }) =>
    ticketSystemsService.save(id, payload),
  );
export const useDeleteTicketSystem = () => useTicketSystemsChange((id: string) => ticketSystemsService.remove(id));
export const useLookUpTicket = () =>
  useTicketSystemsChange(
    async ({ id, ticket }: { id: string; ticket: string }) => (await ticketSystemsService.lookUp(id, ticket)).data,
  );
