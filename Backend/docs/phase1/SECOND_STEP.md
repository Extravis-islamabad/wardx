# The second step of signing in

After the password PAMX can ask for a second step. **Your security** (click your name) is where
people set up their own; **People → Roles** decides who must have one.

| | Console | SSH gateway |
|---|---|---|
| Authenticator app (TOTP) | yes | yes |
| Security key or passkey (FIDO2) | yes | no: use a one-time password |
| Recovery code, each once | yes | yes |
| Your company's RADIUS server or Duo | yes | yes |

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

## The company's own system: RADIUS or Duo

**People → Second step** (permission `directory.manage`). One system for each company, asked about
everyone or only about some roles. It counts from a person's next sign-in on.

- It stands beside people's own apps and keys. Whoever has one can answer with either.
- **While it is down, nobody is waved through.** People with an app, key or recovery code of their
  own still get in; the others wait. Give at least the administrators one of their own. PAMX
  refuses settings that would apply to whoever saves them if they have none.
- A person it covers can set up an app of their own after signing in, and use that from then on.
- **Break-glass access** still needs a second step of the person's own.
- A wrong code, a refused request and one nobody answered count towards the lock of the account.
  The system being down does not.
- **Try it on yourself** on the same page shows what the system says about you.

### RADIUS

Add PAMX there as a client (NAS), with a shared secret, for every PAMX server's address.

- PAMX sends the user name (or e-mail address), the code as PAP, `NAS-Identifier` "PAMX" and the
  person's address as `Calling-Station-Id`. Challenges (a next code, a new PIN) are shown to the
  person, in the console and over SSH.
- **The server has to sign its answers** with a Message-Authenticator. Without one, an answer can be
  forged (BlastRADIUS, CVE-2024-3596), and PAMX ignores it. Servers patched since July 2024 can;
  some need it switched on for the client.
- RADIUS itself hides little: keep it inside the network, or in a VPN, and use a long random secret.
- For servers that ask the phone when they get a certain word instead of a code (such as Duo's
  Authentication Proxy), enter that word. Otherwise people always type a code.
- Several servers are asked in order, the next one only when the one before says nothing for the
  whole waiting time.
- **Microsoft's NPS extension for Entra MFA does not fit here:** it wants the person's Windows
  password, which PAMX does not pass on. Use [single sign-on](SINGLE_SIGN_ON.md) with Entra ID.

### Duo

In the Duo Admin Panel protect the application **Auth API** and copy its integration key, secret key
and API hostname. PAMX needs to reach that host on port 443, and its clock has to be right to within
five minutes.

- People get a request on their phone, or type a passcode. They must be enrolled in Duo already.
- What Duo's administrators decided holds: someone in bypass there passes, someone denied does not.
- **Verified Push** (typing a number shown on the screen) is not supported yet. Calls and text
  messages are not offered.

## Changes are confirmed

Whoever has a second step proves it before they add another, remove one, get new recovery codes or
turn it off, so a session left open cannot be used to add a stranger's key. Wrong answers count
towards the same lock as wrong passwords. The only key cannot be removed while there is no app;
turning two-step sign-in off removes everything.

Whoever knows a password cannot use it to start counting anew: wrong codes are forgotten only once
the second step is passed.

Lost everything? An admin uses **Reset MFA** on the person's page: app, keys and recovery codes go,
and the person's sessions end. The activity log has each of these: `mfa.enable` (with the
method), `mfa.key_remove`, `mfa.disable`, `mfa.reset`; each second step
is `auth.mfa` with the method, and changes to the company's system are `second_step.save` and
`second_step.delete`.

## Tried, and not tried

The automated tests use a key in software, a RADIUS server built with another library (pyrad) and a
make-believe Duo; the signature PAMX sends to Duo is compared with that of Duo's own client. The
console was tried in Chrome with Chrome's own virtual key. A physical key, Windows Hello, phones,
Firefox and Safari, a real RADIUS product and the real Duo have not been tried yet.
