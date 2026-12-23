import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { companiesService, type CompanyInput } from '@/services/identity-services';
import { authKeys } from '@/features/auth/hooks/authKeys';

const companiesKey = ['companies'] as const;

export function useCompanies() {
  return useQuery({ queryKey: companiesKey, queryFn: async () => (await companiesService.list()).data });
}

function useCompanyChange<T>(mutationFn: (input: T) => Promise<unknown>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: () =>
      Promise.all([
        qc.invalidateQueries({ queryKey: companiesKey }),
        // The sidebar shows the signed-in person's company.
        qc.invalidateQueries({ queryKey: authKeys.me() }),
      ]),
  });
}

export const useAddCompany = () => useCompanyChange((payload: CompanyInput) => companiesService.create(payload));

export const useUpdateCompany = () =>
  useCompanyChange(({ id, ...changes }: { id: string; name?: string; suspended?: boolean }) =>
    companiesService.update(id, changes),
  );
