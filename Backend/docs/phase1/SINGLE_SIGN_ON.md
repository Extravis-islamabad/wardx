# Single sign-on

People sign in to the console with their company account: Microsoft Entra ID, AD FS, Okta, Keycloak,
Google Workspace or any other provider that speaks OpenID Connect or SAML 2.0. Set it up under
**People → Single sign-on** (permission `directory.manage`). Each company has its own providers.
Signing in with a PAMX or directory password keeps working beside it, so a provider that is down
does not lock administrators out: keep at least one administrator with a PAMX password.

The console has to be opened at an https address: the provider sends people back to it.

## Set up OpenID Connect (recommended)

1. New provider → OpenID Connect. Copy the **redirect address** it shows.
2. At the provider, register a web application with that redirect address. Take its client ID,
   client secret and issuer.
   - *Entra ID*: App registrations → New; Certificates & secrets; Token configuration → add the
     `groups` claim. Issuer `https://login.microsoftonline.com/<tenant ID>/v2.0`. Groups arrive as
     object IDs, so map those, not names.
   - *Okta*: issuer of the authorization server; add a `groups` claim to the ID token.
   - *Keycloak*: issuer `https://<host>/realms/<realm>`; add a group membership mapper, or use
     `realm_access.roles` as the groups claim.
   - *Google*: issuer `https://accounts.google.com`; it sends no groups. Use `email` as the user name.
3. Enter them in PAMX, map groups to roles, save, press **Test**, then sign in in a private window.

## Set up SAML

1. New provider → SAML. Copy the **entity ID** and **reply address** to the provider.
2. Load the provider's metadata file, or enter its entity ID, redirect sign-in address and signing
   certificate.
3. For Entra ID and AD FS press the button that fills in Microsoft's attribute names. Without an
   attribute for the user name, the NameID is taken.

The assertion or the whole response has to be signed. Not supported: encrypted assertions, signed
requests, sign-ins that start at the provider ("IdP-initiated"), and single logout.

## Rules

| | |
|---|---|
| Who may sign in | Whoever is in a mapped group, or everyone if a role is set for the rest |
| Role | The highest of the mapped groups, refreshed at every sign-in |
| Folders by group | A folder can be shared with a group by the name the provider sends |
| Same name as an existing user | Refused, unless *Take over PAMX users of the same name* is on; then that user keeps their role and password |
| Renamed at the provider | Still the same person: PAMX goes by the provider's own identifier |
| Second factor | PAMX's own MFA as for everyone, unless *The provider asks for a second factor* is on |
| Removed at the provider | No new sign-in; an open one lasts until *Ask the provider again after* (12 hours). To end it at once, switch the user off in PAMX |
| Sign-in networks, switched-off and locked users | Apply as for everyone |
| Break-glass | Only for users with a PAMX password |

User names with `%`, `/`, `\` or `:` are refused, because these mean something in the SSH gateway's
login names.

## SSH

The gateway asks for a password, and PAMX has none for these people. In the console, **Connect**
gives a one-time password: it works once, within five minutes, and from the address the console was
used from. Everybody can use it, also instead of a password and a code.

## How it is protected

- Every answer belongs to one sign-in that PAMX started, is taken once, and works only in the browser
  tab that started it. Tokens are never in an address.
- OpenID Connect: code flow with PKCE; the ID token's signature, issuer, audience, nonce and time are
  checked, and only algorithms with a public key are accepted.
- SAML: only what the signature covers is read, no document types or entities; issuer, audience,
  recipient, request and time are checked.
- The client secret is sealed in the vault, never shown, and needed again when the issuer changes.
- Refused sign-ins are in the audit trail, and the last reason is on the provider's page.

## What was tested

Against an OpenID Connect server and a SAML signer in the test suite, including forged, replayed,
expired and wrapped answers. Not yet against a real Entra ID, Okta, Keycloak or AD FS.
