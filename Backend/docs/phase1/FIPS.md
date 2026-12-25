# FIPS mode

Built 2026-12-25. For organisations that may use only FIPS 140-3 validated cryptography. The backend
image can be built so that all its cryptography is done by OpenSSL's validated module and nothing
else is allowed.

| | |
|---|---|
| Module | OpenSSL FIPS Provider 3.5.9 |
| Certificate | [CMVP #5586](https://csrc.nist.gov/projects/cryptographic-module-validation-program/certificate/5586), FIPS 140-3, level 1, valid until 2031-11-12 |

## Turning it on

In `.env` next to `docker-compose.yml`:

```
WARDX_FIPS=1
```

then `docker compose up -d --build`. The first build takes 10 to 30 minutes, because OpenSSL's module
and Python's `cryptography` are compiled. PAMX refuses to start when the mode is on and the module is
not in use. "Encryption keys" in the console says that it is on. Removing the line and building again
turns it off.

Everything stored stays readable both ways. Passwords people sign in with are stored as PBKDF2
(SHA-256, 600,000 rounds) instead of argon2id, which is not an approved algorithm. An older one is
still checked with argon2id once, and replaced when its owner signs in. The client secrets of
applications stay argon2id until a new one is made: **make new ones** after turning the mode on.
The same goes for lock passwords of extra locks until they are changed.

## What changes

- **SSH** to servers, and from people to the gateway: only AES, SHA-2, NIST curves, Diffie-Hellman
  with 2048 bits or more, and ML-KEM with a NIST curve. Old devices that know only SHA-1 or
  `curve25519` cannot be reached any more.
- **TLS**: what the module allows, so 1.2 and 1.3 without ChaCha20 or X25519.
- **RADIUS** cannot be used for two-step sign-in: it is built on MD5. Duo can.
- **PostgreSQL** servers that keep passwords as MD5 get no new passwords until
  `password_encryption` is `scram-sha-256`.
- Extra locks work: the module has ML-KEM.

## What it does not cover

- The mode is about the **backend image**: API, scheduler and gateway. The web server (nginx),
  PostgreSQL, guacd for remote desktops and the browser of the web launcher are other people's images
  with cryptography of their own. For a strict reading, put a validated TLS terminator in front of the
  console, encrypt disks with a validated product, and do without remote desktops: RDP's NTLM sign-in
  uses MD4 and RC4.
- The connection to PostgreSQL inside the compose network is not encrypted.
- Oracle's sign-in uses the driver's own steps, partly outside the module's approved services.
- Level 1 certificates are for tested platforms. On others the vendor's statement counts; an auditor
  may want the host to be on the list of the module's security policy.
- **PAMX itself is not certified.** It uses a certified module, which is what most rules ask for, but
  whether that is enough is for the auditor to say.
- For the master key, an HSM with its own certificate can be used on top (`HSM.md`).

## How it is built

`Backend/Dockerfile` with `FIPS=1` compiles `fips.so` from exactly the validated source (its SHA-256 is
in the file), and `cryptography` against Debian's OpenSSL, whose updates continue. `docker/fips/openssl.cnf`
loads the module and lets every request go only there (`fips=yes`). What PAMX chooses itself is in
`src/core/fips.py`. The module version is not raised without a certificate for the new one.

GitHub builds this image and runs the tests in it (`.github/workflows/fips.yml`) once a week and when
something changes that it depends on. It is apart from the other tests because it takes long, and does
not hold up a deployment.
