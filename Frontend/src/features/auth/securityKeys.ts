/** Talking to security keys through the browser (WebAuthn). The API wants bytes, JSON has base64url. */
import type { KeyAnswer, KeyAsk } from '@/services/auth-services';

const toBytes = (text: string): Uint8Array<ArrayBuffer> => {
  const plain = atob(text.replace(/-/g, '+').replace(/_/g, '/'));
  return Uint8Array.from(plain, (c) => c.charCodeAt(0));
};

const toText = (bytes: ArrayBuffer): string =>
  btoa(Array.from(new Uint8Array(bytes), (b) => String.fromCharCode(b)).join(''))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '');

interface Descriptor {
  type: 'public-key';
  id: string;
}

const descriptors = (list: unknown): PublicKeyCredentialDescriptor[] =>
  ((list as Descriptor[] | undefined) ?? []).map((d) => ({ type: d.type, id: toBytes(d.id) }));

/** Browsers have this only on https addresses with a name, and on localhost. */
export const keysWorkHere = (): boolean =>
  !!window.PublicKeyCredential && !/^(\d+\.){3}\d+$|^\[/.test(window.location.hostname);

export const KEYS_NEED = 'Security keys need PAMX to be opened at an https address with a name, not an IP address.';

const asked = async (run: () => Promise<Credential | null>): Promise<PublicKeyCredential> => {
  try {
    const credential = await run();
    if (credential) return credential as PublicKeyCredential;
  } catch (e) {
    if (e instanceof DOMException && e.name === 'InvalidStateError') throw new Error('This key is already added.');
  }
  // Browsers do not say whether it was cancelled, took too long, or no key was there.
  throw new Error('The security key was not used. Try again.');
};

const answer = (ask: KeyAsk, c: PublicKeyCredential, response: Record<string, string>): KeyAnswer => ({
  challenge_id: ask.challenge_id,
  response: { id: c.id, rawId: toText(c.rawId), type: c.type, clientExtensionResults: {}, response },
});

/** Makes a new credential on a key. */
export async function makeKey(ask: KeyAsk): Promise<KeyAnswer> {
  const o = ask.options;
  const user = o.user as { id: string; name: string; displayName: string };
  const c = await asked(() =>
    navigator.credentials.create({
      publicKey: {
        ...(o as unknown as PublicKeyCredentialCreationOptions),
        challenge: toBytes(o.challenge as string),
        user: { ...user, id: toBytes(user.id) },
        excludeCredentials: descriptors(o.excludeCredentials),
      },
    }),
  );
  const r = c.response as AuthenticatorAttestationResponse;
  return answer(ask, c, {
    clientDataJSON: toText(r.clientDataJSON),
    attestationObject: toText(r.attestationObject),
  });
}

/** Has one of the keys sign. */
export async function signWithKey(ask: KeyAsk): Promise<KeyAnswer> {
  const o = ask.options;
  const c = await asked(() =>
    navigator.credentials.get({
      publicKey: {
        ...(o as unknown as PublicKeyCredentialRequestOptions),
        challenge: toBytes(o.challenge as string),
        allowCredentials: descriptors(o.allowCredentials),
      },
    }),
  );
  const r = c.response as AuthenticatorAssertionResponse;
  return answer(ask, c, {
    clientDataJSON: toText(r.clientDataJSON),
    authenticatorData: toText(r.authenticatorData),
    signature: toText(r.signature),
  });
}
