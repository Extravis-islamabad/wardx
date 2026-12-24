# The second step of signing in

After the password PAMX can ask for a second step. **Your security** (click your name) is where
people set up their own; **People → Roles** decides who must have one.

| | Console | SSH gateway |
|---|---|---|
| Authenticator app (TOTP) | yes | yes |
| Security key or passkey (FIDO2) | yes | no: use a one-time password |
| Recovery code, each once | yes | yes |

Someone can have an app, up to 20 keys, or both, and answers with whichever is at hand.

## Security keys and passkeys

A YubiKey or similar, Windows Hello, Touch ID, or a phone. A key signs the address the browser
shows, so a page that only looks like PAMX gets nothing it could use.

- **The console needs an https address with a name**, such as `https://pamx.example.com`. Browsers
  offer no keys on `http://` or on a bare IP address (`localhost` is the exception, for trying out).
- **A key belongs to the name it was made at.** If the console moves to another name, people add
  their keys again; they get in with their app or a recovery code. Decide on the name first.
- **SSH cannot ask for a key.** Whoever has only keys takes a one-time password from an account's
  **Connect** button, which they reach after signing in to the console with their key.
- PAMX accepts any make of key and does not ask for proof of the model. It asks for a PIN or
  fingerprint where the key offers one, but does not insist: the password was the other factor.

## Changes are confirmed

Whoever has a second step proves it before they add another, remove one, get new recovery codes or
turn it off, so a session left open cannot be used to add a stranger's key. Wrong answers count
towards the same lock as wrong passwords. The only key cannot be removed while there is no app;
turning two-step sign-in off removes everything.

Lost everything? An admin uses **Reset MFA** on the person's page: app, keys and recovery codes go,
and the person's sessions end. The activity log has each of these: `mfa.enable` (with the
method), `mfa.key_remove`, `mfa.disable`, `mfa.reset`.

## Tried, and not tried

The automated tests use a key in software, and the console was tried in Chrome with Chrome's own
virtual key. A physical key, Windows Hello, phones, Firefox and Safari have not been tried yet.
