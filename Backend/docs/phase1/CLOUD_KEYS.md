# Keys and passwords in AWS, Google Cloud and Azure

Built 2026-12-25; tested on stand-ins only, never on the real clouds.

| Account | User name | Secret | Who makes the new one |
|---|---|---|---|
| AWS access key | id of the key (`AKIA...`) | its secret | AWS; the id is new too, so the account's user name in PAMX changes |
| Google Cloud service account | its e-mail address | its key file (JSON) | Google |
| Azure application (Entra ID) | application (client) id | its client secret | Microsoft |
| Azure person (Entra ID) | sign-in name (`someone@contoso.com`) | password | PAMX, as anywhere else |

Targets have the protocol API and one address: `amazonaws.com` (`amazonaws.com.cn` in China),
`googleapis.com`, or for Azure **the tenant**: one of its domains, or its id. The secret is stored
as a password or an API key.

## How a key changes

PAMX cannot choose such a key, so the order differs from ROTATION.md §5:

1. The provider is asked for a second key. The old one stays valid.
2. The answer is stored in the vault at once, before anything else.
3. PAMX signs in with the new key. A new key is not known everywhere at once, so it is tried for half
   a minute, then again after one and after five minutes.
4. Only then is the old key deleted, and the usual final check follows.

If the new key never works, it is deleted again and the old one stays. If PAMX stops, or the answer
is lost, between 1 and 2, there is a key nobody has:

- **AWS** allows two keys per user. The next attempt sees both, changes nothing and names them. PAMX
  never deletes a second key by itself: it may be in use. So a user whose key PAMX rotates should
  have **one** key.
- **Azure**: the secret has the name of PAMX's job, and the next attempt removes it.
- **Google**: the job fails, says so and raises an alert; look at the service account's keys.

Applications that fetch the key from PAMX get the new one, but **should ask by account or tag, not by
the access key id**, since that changes. Copies outside PAMX stop working.

## Rights

| | An account changes itself | Through a reconcile account |
|---|---|---|
| AWS | `iam:ListAccessKeys`, `iam:CreateAccessKey`, `iam:DeleteAccessKey` on its own user (`arn:aws:iam::*:user/${aws:username}`) | the same on the user, and `iam:GetAccessKeyLastUsed` |
| Google Cloud | role Service Account Key Admin on itself; the IAM API is switched on; no policy forbids new keys (`iam.disableServiceAccountKeyCreation`) | the same on the service account |
| Azure application | Graph permission `Application.ReadWrite.OwnedBy`, and the application is its own owner | the same as owner, or `Application.ReadWrite.All` |
| Azure person | not possible | an application with `User-PasswordProfile.ReadWrite.All` and the role User Administrator (a higher one for administrators) |

A new client secret is valid for two years (Microsoft's default); rotate more often than that. If
several secrets of an application begin with the same three characters, PAMX does not guess and
asks for a person.

## People in Entra ID

- The password is checked with the reconcile account's application, by signing in with it
  (the grant "resource owner password credentials"). The application needs admin consent for `openid`;
  where a policy blocks this grant altogether, PAMX cannot check the password.
- If Entra ID then asks for a second factor or a policy stops the sign-in, the password was right,
  and PAMX counts it so.
- People who come from a local Active Directory: change them there (ROTATION.md), not here. People
  who sign in through another system have no password here.

## Not there yet

Console passwords of AWS users (AWS has no way to check one; use IAM Identity Center or an SSO),
Google Workspace people, Azure's national clouds, certificates in place of client secrets.

## Discovery

DISCOVERY.md; for Azure people, applications and who holds an administrator role. It needs the
Graph permission `Directory.Read.All`. Azure's virtual machines are not listed yet.
