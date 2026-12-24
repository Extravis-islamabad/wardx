/** Where to go after signing in, for links from outside. In the tab only, so it survives a trip
 *  to an identity provider and nothing else. */
const KEY = 'pamx.after-login';

export function rememberPlace(place: string): void {
  try {
    sessionStorage.setItem(KEY, place);
  } catch {
    // Without storage the person lands on the overview.
  }
}

export function rememberedPlace(): string | null {
  try {
    return sessionStorage.getItem(KEY);
  } catch {
    return null;
  }
}

/** Called by the page it leads to. */
export function forgetPlace(): void {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    // Nothing was kept either.
  }
}
