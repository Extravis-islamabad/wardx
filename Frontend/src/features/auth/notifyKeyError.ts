import { isAxiosError } from 'axios';
import { notify } from '@/utils/notify';

/** What the browser said about a key; the API's own failures were toasted already. */
export const notifyKeyError = (e: unknown) => {
  if (!isAxiosError(e)) notify.error(e instanceof Error ? e.message : 'The security key was not used. Try again.');
};
