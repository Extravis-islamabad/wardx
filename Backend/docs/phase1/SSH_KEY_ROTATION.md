# SSH key rotation

Accounts whose secret is an **SSH private key**, on **Linux and Unix** targets over SSH, are rotated
like passwords: on demand, on a schedule, after use, with verify and reconcile. The same switches
apply (`WARDX_ROTATION_ENABLED`, "rotation allowed" on the target, a pinned host key), and the
folder's rotation policy now covers these accounts too.

## What happens

| Step | |
|---|---|
| `store_candidate` | A new key is made and stored in the vault. |
| `change` | Its public half goes next to the old one in `~/.ssh/authorized_keys`. |
| `verify_new_key` | A fresh login with the new key. |
| `remove_old_key` | Only now is the old line removed. |
| `verify`, `verify_negative` | A login with the new key works, one with a random key does not. |

- **Nobody is locked out.** If the server does not take the new key, it is removed again
  (`remove_new_key`) and the old one stays in use.
- If the old one cannot be removed, the job needs attention: both keys work until someone decides.
- The new key is of the kind the account has now: RSA with at least 3072 bits, ECDSA on the same
  curve, or Ed25519 (also in place of DSA).
- The new line keeps the old one's options, such as `from=` and `command=`. Other lines stay as they
  are.
- Only public keys are sent. The file is written beside the old one and moved into place, and not
  at all if someone else changed it at that moment.

## Through a reconcile account

For a key that is lost or no longer accepted. The other account may log in with a password or a key.
PAMX works **as the account itself**, never as root, so this is enough in sudoers:

```
pamxadmin ALL=(deploy,backup) NOPASSWD: /bin/sh, /usr/bin/sh
```

This gives `pamxadmin` everything those accounts can do. If PAMX has the old key, its line is removed.

## Not possible

- Keys kept elsewhere: another `AuthorizedKeysFile`, `AuthorizedKeysCommand`, LDAP, or a file that is
  a link. PAMX notices, changes nothing and says so.
- Keys with a passphrase, SSH certificates, and keys on network devices.
- **Copies.** If the same private key is also used outside PAMX, or its public half is on other
  servers, those are not updated. Give each account a key of its own, or let applications fetch it
  from PAMX.

## Tests

`tests/integration/rotation/test_ssh_keys.py` runs against a real `sh`, and on GitHub also against
a real OpenSSH server with sudo. Not tried yet on AIX, Solaris, BusyBox systems, or with SELinux.
