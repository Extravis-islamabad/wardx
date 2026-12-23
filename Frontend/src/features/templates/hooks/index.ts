import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { inventoryKeys } from '@/features/inventory/hooks/inventoryKeys';
import { templatesService, type TemplatePayload } from '@/services/inventory-services';

export function useTemplates(options: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: inventoryKeys.templates(),
    queryFn: async () => (await templatesService.list()).data,
    enabled: options.enabled ?? true,
  });
}

function useTemplateChange<T>(mutationFn: (input: T) => Promise<unknown>) {
  const qc = useQueryClient();
  // Accounts show their template's labels.
  return useMutation({ mutationFn, onSuccess: () => qc.invalidateQueries({ queryKey: inventoryKeys.all }) });
}

export const useSaveTemplate = () =>
  useTemplateChange(({ id, payload }: { id: string | null; payload: TemplatePayload }) =>
    id ? templatesService.update(id, payload) : templatesService.create(payload),
  );

export const useDeleteTemplate = () => useTemplateChange((id: string) => templatesService.remove(id));
