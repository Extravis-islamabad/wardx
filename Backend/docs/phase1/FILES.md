# Files kept with an account

Built 2026-12-25. Certificates, licences, recovery codes, configurations: up to 20 files of 10 MB
each per account, also for the entries of a personal folder. In the console: the account's menu
(⋮), **Files**.

| Who | What |
|---|---|
| May list the account | names, sizes, SHA-256, who added them |
| May manage accounts, in PAMX and in the folder | add and delete |
| Holds an active check-out and may see the secret | read them, next to the secret |
| Break-glass | read them, like the secret |

- The content is sealed in the vault like a password, with a data key of its own, and moves to new
  keys with the others (TENANCY_KEYS.md). Deleting a file, its account or its target destroys it.
- There are no versions: to replace a file, delete it and add the new one. A second file of the same
  name is refused.
- A file is always a download, never shown as a page, and its name loses paths and hidden
  characters. **PAMX does not scan files for viruses.**
- Audited: `account.file_add`, `account.file_delete`, `secret.file_read`, with name and SHA-256.
- They are in the database, so in every backup and replica. For large files use a file server.
- Rotation does not touch them: a certificate that belongs to a rotated key is replaced by hand.
- Applications (credential provider, SDK) do not get them yet.

API: `GET`/`POST /accounts/{id}/files` (the body is the file, `?name=`),
`DELETE /accounts/{id}/files/{file_id}`, `POST /checkouts/{id}/files/{file_id}`.
