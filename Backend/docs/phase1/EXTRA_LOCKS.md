# Extra locks

Built 2026-12-25. For the few credentials that not even an administrator may read. One under an
extra lock opens only for the people of that lock, each with a **lock password** of their own that
PAMX does not know. Rights on the folder are needed as before; the lock comes on top.

## Using them

1. Everybody concerned sets a lock password: Security, "Lock password" (12 characters or more, not
   the one they sign in with).
2. Vault setup, "Extra locks": make a lock. You are its first member. Under "People", let others in.
   **Let in at least two**: nobody can reset a lock password.
3. On a credential: "Put an extra lock on" in its menu. Whoever does it manages the credential, may
   see its password, and is one of the lock's people.

"Get access" then asks for the lock password. A new password can be stored without one. It is
sealed for the lock at once, and whoever stored it cannot read it back.

## What no longer works for such a credential

PAMX has no key to it, so it cannot use it either: no sessions, desktops or web sites opened by
PAMX, no verifying or changing the password, no fetching by applications, no emergency access. It is
meant for passwords people type themselves. Not possible for personal entries, for credentials with
files or filled-in secret fields, and for those PAMX uses to repair others.

## When something is forgotten or somebody leaves

- **Forgotten lock password**: "I forgot it" makes the person leave every lock. They set a new one,
  and another member lets them in again. Refused while they are the only one who could open
  something.
- **Nobody knows it**: "Nobody knows the password" takes the lock off and deletes the stored
  password. Set a new one on the system by hand and store that.
- **Somebody leaves**: take them out of the lock and change the passwords they have seen.
- **Five wrong lock passwords** make a pause of 15 minutes. Every wrong one is in the activity log,
  as is every opening and every change of a lock and its people.

## How it works

```
lock password --argon2id--> key --> the person's private key
the person's private key        --> the lock's private key
the lock's private key          --> the credential's password
```

- People and locks have ML-KEM-1024 key pairs (FIPS 203), which are meant to hold against quantum
  computers too; the sealing is AES-256-GCM (`src/vault/extra_lock.py`).
- What is sealed goes into the vault like every secret, so a stolen database needs the master key
  *and* a lock password.
- When a lock is put on, the older versions of the password are deleted. **Backups made before still
  hold it without the lock**: change the password on the system afterwards if that matters.
- `VaultService.read` refuses what is under a lock. Every part of PAMX reads secrets through it, so
  a new feature cannot forget the lock.
- The lock password and the opened password pass through the server's memory while somebody opens
  one. Whoever controls the running server could read them there; the lock protects against people
  with rights in PAMX, and against stolen databases, backups and master keys.
