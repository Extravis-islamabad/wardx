import { useAuth } from '@/context/AuthContext';

const MAIN_COMPANY = 'default';

/** The client id as the application must send it: outside the main company, with the company's code. */
export function useFullClientId() {
  const { user } = useAuth();
  const code = user?.company_code;
  return (clientId: string) => (code && code !== MAIN_COMPANY ? `${code}/${clientId}` : clientId);
}
